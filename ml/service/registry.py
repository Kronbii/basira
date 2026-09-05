"""Model registry: loads registry.yaml and builds the council adapters.

The spec carried here is the single source of truth for how each real
checkpoint is built and fed:

* ``framework`` + ``arch`` (+ ``encoder_truncate``) say how to construct the
  encoder module — ``timm.create_model(arch)`` or
  ``torchvision.models.<arch>().features[:encoder_truncate]``.
* ``input_size`` and ``normalization`` say how to preprocess. Normalization is
  keyed by modality (with an optional ``default``) because VisionFM uses a
  different mean/std for fundus than for OCT, and none of the three models
  uses ImageNet statistics for every modality.
* ``encoder_state_key`` / ``encoder_key_prefix`` say how to dig the encoder
  tensors out of the published checkpoint (VisionFM nests under
  ``visionfm_state_dict``; HRVRL's classifier encoder is the ``sn_unet.``
  subtree of a much larger GAN checkpoint).
* ``feature_mode`` + ``embedding_dim`` say how to pool the encoder output.
* ``heads`` lists the *published, actually-trained* classification heads with
  their native label spaces and the mapping into canonical fundus-v1.

A model with no trained head is an encoder-only model: it can produce
embeddings but must never produce a diagnosis, so its adapter declines to
serve and the deterministic mock takes the seat (``stub: true``).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from .adapters.base import BaseAdapter
from .adapters.hrvrl import HRVRLAdapter
from .adapters.mock import MockAdapter
from .adapters.retfound_green import RetFoundGreenAdapter
from .adapters.visionfm import VisionFMAdapter
from .config import Settings
from .labels import (  # re-exported for convenience  # noqa: F401
    CANONICAL_LABELS,
    DISPLAY_NAMES,
    REFERABLE_LABELS,
    is_referable,
    map_to_canonical,
    urgency_for,
)

logger = logging.getLogger(__name__)

REGISTRY_PATH = Path(__file__).resolve().parent / "registry.yaml"

# Real adapter implementations, keyed by model_id. A model_id without an
# entry here (or whose real adapter fails to load) is served by MockAdapter.
REAL_ADAPTER_CLASSES: dict[str, type] = {
    "retfound_green": RetFoundGreenAdapter,
    "visionfm": VisionFMAdapter,
    "hrvrl": HRVRLAdapter,
}

Framework = Literal["timm", "torchvision"]
# How the encoder's token/spatial output is reduced to one embedding vector.
#   avg_pool         - ViT: mean over patch tokens (prefix tokens excluded)
#   cls_last4_concat - ViT: CLS token of the last 4 blocks, concatenated
#   gap              - CNN: global average pool over the final feature map
FeatureMode = Literal["avg_pool", "cls_last4_concat", "gap"]
# How a fundus image is framed before the resize to input_size.
PreprocessMode = Literal["fov_crop", "square_pad"]

NORMALIZATION_DEFAULT_KEY = "default"


class NormalizationSpec(BaseModel):
    """Per-channel mean/std applied after scaling pixels to [0, 1]."""

    model_config = ConfigDict(frozen=True)

    mean: tuple[float, float, float]
    std: tuple[float, float, float]

    @field_validator("std")
    @classmethod
    def _std_is_positive(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if any(component <= 0.0 for component in value):
            raise ValueError(f"normalization std must be positive, got {value}")
        return value


class HeadSpec(BaseModel):
    """One *trained* classification head published with a model.

    ``native_labels`` is the head's own label space in checkpoint output order
    — the order matters, because logit index i is read as native_labels[i].
    ``label_map`` folds that space into canonical fundus-v1.
    """

    model_config = ConfigDict(frozen=True)

    head_id: str
    file: str
    state_key: str | None = None
    modality: str
    native_labels: tuple[str, ...]
    label_map: dict[str, str]
    notes: str = ""
    # True only when the native_labels ORDER was checked against the
    # published checkpoint / paper. An unverified order means logit i might
    # not be native_labels[i], so the adapter logs a loud warning when it
    # serves such a head. The adapter always hard-checks the head's output
    # dimension against len(native_labels) regardless.
    label_order_verified: bool = False

    @field_validator("native_labels")
    @classmethod
    def _labels_non_empty(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("head native_labels must not be empty")
        if len(set(value)) != len(value):
            raise ValueError(f"duplicate native label in head: {value}")
        return value

    @model_validator(mode="after")
    def _label_map_is_total_and_canonical(self) -> "HeadSpec":
        unknown = set(self.label_map.values()) - set(CANONICAL_LABELS)
        if unknown:
            raise ValueError(
                f"head {self.head_id}: label_map targets not canonical: {sorted(unknown)}"
            )
        # Every logit the head can emit must have a declared canonical target,
        # otherwise probability mass would silently land in "other".
        uncovered = set(self.native_labels) - set(self.label_map)
        if uncovered:
            raise ValueError(
                f"head {self.head_id}: native labels missing from label_map: "
                f"{sorted(uncovered)}"
            )
        extra = set(self.label_map) - set(self.native_labels)
        if extra:
            raise ValueError(
                f"head {self.head_id}: label_map has entries not in native_labels: "
                f"{sorted(extra)}"
            )
        return self

    @property
    def num_classes(self) -> int:
        return len(self.native_labels)


class ModelSpec(BaseModel):
    model_config = ConfigDict(protected_namespaces=(), frozen=True)

    model_id: str
    display_name: str
    version: str
    modalities: tuple[str, ...]

    # -- architecture ------------------------------------------------------
    framework: Framework
    arch: str
    # Truncate torchvision `features` to this many stages (HRVRL: 6).
    encoder_truncate: int | None = None
    input_size: int
    feature_mode: FeatureMode
    embedding_dim: int

    # -- checkpoint layout -------------------------------------------------
    # Primary encoder file; encoder_files overrides it per modality.
    encoder_file: str
    encoder_files: dict[str, str] = {}
    # Dict key the encoder tensors are nested under, if any.
    encoder_state_key: str | None = None
    # Prefix to strip off encoder tensor names (HRVRL: "sn_unet.").
    encoder_key_prefix: str = ""

    # -- inference ---------------------------------------------------------
    preprocess: PreprocessMode = "fov_crop"
    normalization: dict[str, NormalizationSpec]
    temperature: float
    mock_noise: float

    # -- heads -------------------------------------------------------------
    heads: tuple[HeadSpec, ...] = ()
    # modality -> head_id served by default.
    default_heads: dict[str, str] = {}
    # Legacy single-head fields, still honored by scripts/finetune.py: a head
    # trained locally over the canonical label space lands here.
    head_file: str | None = None
    head_state_key: str | None = None

    # Fallback label space used by the mock and by a locally trained head.
    native_labels: tuple[str, ...]
    label_map: dict[str, str]

    # -- validation --------------------------------------------------------

    @field_validator("label_map")
    @classmethod
    def _targets_are_canonical(cls, value: dict[str, str]) -> dict[str, str]:
        unknown = set(value.values()) - set(CANONICAL_LABELS)
        if unknown:
            raise ValueError(f"label_map targets not canonical: {sorted(unknown)}")
        return value

    @field_validator("input_size", "embedding_dim")
    @classmethod
    def _positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError(f"must be positive, got {value}")
        return value

    @field_validator("temperature")
    @classmethod
    def _temperature_positive(cls, value: float) -> float:
        if value <= 0.0:
            raise ValueError(f"temperature must be positive, got {value}")
        return value

    @model_validator(mode="after")
    def _check_coherence(self) -> "ModelSpec":
        if not self.modalities:
            raise ValueError(f"{self.model_id}: modalities must not be empty")

        # Every declared modality must resolve a normalization.
        if NORMALIZATION_DEFAULT_KEY not in self.normalization:
            missing = [m for m in self.modalities if m not in self.normalization]
            if missing:
                raise ValueError(
                    f"{self.model_id}: no normalization for modality {missing} "
                    f"and no '{NORMALIZATION_DEFAULT_KEY}' entry"
                )

        # torchvision truncation only makes sense with an explicit stage count.
        if self.framework == "torchvision" and self.encoder_truncate is None:
            raise ValueError(
                f"{self.model_id}: torchvision encoders must declare encoder_truncate"
            )

        head_ids = [head.head_id for head in self.heads]
        if len(set(head_ids)) != len(head_ids):
            raise ValueError(f"{self.model_id}: duplicate head_id in heads")

        for head in self.heads:
            if head.modality not in self.modalities:
                raise ValueError(
                    f"{self.model_id}: head {head.head_id} declares modality "
                    f"'{head.modality}' which the model does not serve"
                )

        for modality, head_id in self.default_heads.items():
            if modality not in self.modalities:
                raise ValueError(
                    f"{self.model_id}: default_heads names unserved modality '{modality}'"
                )
            if head_id not in head_ids:
                raise ValueError(
                    f"{self.model_id}: default_heads['{modality}'] = '{head_id}' "
                    f"is not a declared head"
                )

        for modality in self.encoder_files:
            if modality not in self.modalities:
                raise ValueError(
                    f"{self.model_id}: encoder_files names unserved modality '{modality}'"
                )
        return self

    # -- resolution helpers ------------------------------------------------

    def normalization_for(self, modality: str) -> NormalizationSpec:
        spec = self.normalization.get(modality)
        if spec is None:
            spec = self.normalization.get(NORMALIZATION_DEFAULT_KEY)
        if spec is None:  # pragma: no cover - blocked by the validator
            raise KeyError(f"{self.model_id}: no normalization for modality '{modality}'")
        return spec

    def encoder_file_for(self, modality: str) -> str:
        return self.encoder_files.get(modality, self.encoder_file)

    def head_by_id(self, head_id: str) -> HeadSpec | None:
        for head in self.heads:
            if head.head_id == head_id:
                return head
        return None

    def resolve_head(self, modality: str, override: str | None = None) -> HeadSpec | None:
        """The trained head to serve for ``modality``, or None if there is none.

        ``override`` (from HEAD_OVERRIDES) wins when it names a head declared
        for this modality; a mismatched override is ignored with a warning
        rather than silently serving the wrong label space.
        """
        if override:
            head = self.head_by_id(override)
            if head is None:
                logger.warning(
                    "%s: head override '%s' is not a declared head; ignoring.",
                    self.model_id,
                    override,
                )
            elif head.modality != modality:
                logger.warning(
                    "%s: head override '%s' is for modality '%s', not '%s'; ignoring.",
                    self.model_id,
                    override,
                    head.modality,
                    modality,
                )
            else:
                return head

        default_id = self.default_heads.get(modality)
        if default_id is not None:
            return self.head_by_id(default_id)
        return None

    @property
    def has_published_head(self) -> bool:
        return bool(self.heads)


class Registry:
    """Ordered council roster parsed from registry.yaml."""

    def __init__(self, specs: list[ModelSpec]) -> None:
        self.specs = specs
        self.by_id = {spec.model_id: spec for spec in specs}

    @classmethod
    def load(cls, path: Path = REGISTRY_PATH) -> "Registry":
        with path.open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        specs = [ModelSpec(**entry) for entry in raw["models"]]
        if len({spec.model_id for spec in specs}) != len(specs):
            raise ValueError("duplicate model_id in registry.yaml")
        return cls(specs)

    def council_index(self, model_id: str) -> int:
        """Position in the full roster — the mock's dissent/split scenarios are
        anchored to this fixed order regardless of which models are enabled."""
        for index, spec in enumerate(self.specs):
            if spec.model_id == model_id:
                return index
        raise KeyError(model_id)

    def make_mock(self, model_id: str, encoder_only: bool = False) -> MockAdapter:
        return MockAdapter(
            self.by_id[model_id],
            council_index=self.council_index(model_id),
            council_size=len(self.specs),
            encoder_only=encoder_only,
        )

    def build_adapters(self, settings: Settings) -> dict[str, BaseAdapter]:
        """Instantiate one serving adapter per enabled model.

        Real adapters are used when their weights *and a trained head* load;
        otherwise the deterministic mock takes the seat (stub mode). When the
        encoder loaded but no trained head exists, the mock carries
        ``encoder_only=True`` so /v1/models can report "encoder loaded, head
        missing" instead of a bare "stub".
        """
        enabled = settings.enabled_model_ids
        overrides = settings.head_override_map
        adapters: dict[str, BaseAdapter] = {}
        for spec in self.specs:
            if enabled is not None and spec.model_id not in enabled:
                continue
            adapter: BaseAdapter | None = None
            encoder_only = False
            real_cls = REAL_ADAPTER_CLASSES.get(spec.model_id)
            if real_cls is not None:
                candidate = real_cls(
                    spec, settings, head_override=overrides.get(spec.model_id)
                )
                if candidate.load():
                    adapter = candidate
                else:
                    encoder_only = candidate.encoder_only
            if adapter is None:
                adapter = self.make_mock(spec.model_id, encoder_only=encoder_only)
                adapter.load()
            adapters[spec.model_id] = adapter
        if not adapters:
            raise RuntimeError("no models enabled — check ENABLED_MODELS")
        return adapters
