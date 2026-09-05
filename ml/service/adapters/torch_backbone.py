"""Shared machinery for the real (torch-backed) council adapters.

torch and friends are imported lazily inside ``load()`` so the service starts
and serves stub-mode predictions with only requirements.txt installed.

The contract this base class enforces
-------------------------------------
A real adapter takes its council seat only when, for EVERY modality the model
declares, both of these hold:

1. the encoder checkpoint exists and its tensors load into the constructed
   architecture, and
2. a **trained** classification head is available — either one published with
   the model (``spec.heads``) or one produced locally by
   ``scripts/finetune.py`` (``spec.head_file``).

If the encoder loads but no trained head exists, ``load()`` returns False and
``encoder_only`` becomes True: the deterministic mock takes the seat and
/v1/models reports "encoder loaded, head missing". This is the important
safety property of this module — a randomly initialized head would emit
confident-looking softmax numbers that mean nothing, and this code decides
what a clinician sees, so an untrained head is never allowed to predict.

Loading is all-or-nothing across modalities: a model that could serve fundus
but whose OCT head is missing declines entirely rather than silently changing
which modalities it answers.
"""

from __future__ import annotations

import logging
from abc import abstractmethod
from typing import Any

import numpy as np
from PIL import Image

from ..config import get_settings
from ..explain.routing import saliency_method_for
from ..labels import map_to_canonical
from ..preprocessing.fundus import prepare_fundus
from .base import AdapterResult, BaseAdapter

logger = logging.getLogger(__name__)

# Wrapper prefixes stripped from checkpoint keys when the spec declares no
# explicit encoder_key_prefix (DINO/DDP-style checkpoints carry these).
WRAPPER_PREFIXES: tuple[str, ...] = ("module.", "backbone.", "encoder.")


class LoadedHead:
    """A trained head plus the label space its logits are read against."""

    __slots__ = ("module", "head_id", "labels", "label_map", "source")

    def __init__(
        self,
        module: Any,
        head_id: str,
        labels: list[str],
        label_map: dict[str, str],
        source: str,
    ) -> None:
        self.module = module
        self.head_id = head_id
        self.labels = labels
        self.label_map = label_map
        self.source = source


class TorchEncoderAdapter(BaseAdapter):
    """Base class: real encoder + trained head + temperature + saliency."""

    def __init__(self, spec, settings=None, head_override: str | None = None) -> None:
        super().__init__(spec)
        self.settings = settings or get_settings()
        self.head_override = head_override
        self._torch: Any = None
        # modality -> encoder module (VisionFM ships one encoder per modality)
        self._encoders: dict[str, Any] = {}
        # modality -> LoadedHead
        self._heads: dict[str, LoadedHead] = {}
        self._encoder_loaded = False

    # -- status -------------------------------------------------------------

    @property
    def stub(self) -> bool:
        return False

    @property
    def encoder_only(self) -> bool:
        """Encoder weights loaded, but no trained head — so we do not serve."""
        return self._encoder_loaded and not self._heads

    @property
    def head_id(self) -> str | None:
        for modality in self.spec.modalities:
            head = self._heads.get(modality)
            if head is not None:
                return head.head_id
        return None

    # -- architecture hooks (implemented per model family) ------------------

    @abstractmethod
    def _build_encoder(self, modality: str) -> Any:
        """Construct the (randomly initialized) encoder module."""

    @abstractmethod
    def _embed(self, encoder: Any, tensor: Any) -> Any:
        """Reduce an encoder forward pass to a (1, embedding_dim) tensor."""

    def _feature_map(self, encoder: Any, tensor: Any) -> Any | None:
        """Last-stage (1, C, H, W) feature map, for convnet CAMs. None for ViTs."""
        return None

    # -- loading ------------------------------------------------------------

    def load(self) -> bool:
        try:
            import torch
        except ImportError as exc:
            logger.info("%s: torch unavailable (%s); using mock.", self.model_id, exc)
            return False
        self._torch = torch

        encoders: dict[str, Any] = {}
        for modality in self.spec.modalities:
            encoder = self._load_encoder(modality)
            if encoder is None:
                self._encoders.clear()
                self._heads.clear()
                self._encoder_loaded = False
                return False
            encoders[modality] = encoder
        self._encoder_loaded = True

        heads: dict[str, LoadedHead] = {}
        for modality in self.spec.modalities:
            head = self._load_head(modality, encoders[modality])
            if head is None:
                logger.warning(
                    "%s: encoder loaded but NO trained head for modality '%s' — "
                    "serving the deterministic mock (stub) instead. This model is "
                    "encoder-only: it can produce %d-d embeddings, but it will not "
                    "produce a diagnosis until a head is trained "
                    "(scripts/finetune.py --model %s).",
                    self.model_id,
                    modality,
                    self.spec.embedding_dim,
                    self.model_id,
                )
                # All-or-nothing: do not quietly change which modalities we answer.
                self._encoders.clear()
                self._heads.clear()
                return False
            heads[modality] = head

        for encoder in encoders.values():
            encoder.eval()
        for head in heads.values():
            head.module.eval()

        self._encoders = encoders
        self._heads = heads
        logger.info(
            "%s: REAL weights loaded — arch=%s @%dpx, feature_mode=%s (%d-d), "
            "heads=%s, saliency=%s.",
            self.model_id,
            self.spec.arch,
            self.spec.input_size,
            self.spec.feature_mode,
            self.spec.embedding_dim,
            {m: h.head_id for m, h in heads.items()},
            self._saliency_method(),
        )
        return True

    def _load_encoder(self, modality: str) -> Any | None:
        torch = self._torch
        filename = self.spec.encoder_file_for(modality)
        path = self.settings.weights_dir / filename
        if not path.exists():
            logger.info(
                "%s: encoder weights missing at %s; using mock.", self.model_id, path
            )
            return None
        try:
            encoder = self._build_encoder(modality)
            raw = torch.load(path, map_location="cpu", weights_only=False)
            state = self._extract_encoder_state(raw)
            missing, unexpected = encoder.load_state_dict(state, strict=False)
        except Exception:
            logger.exception(
                "%s: failed to load encoder %s; using mock.", self.model_id, filename
            )
            return None

        total = len(encoder.state_dict())
        matched = total - len(missing)
        if missing:
            logger.warning(
                "%s/%s: %d/%d encoder tensors matched; %d MISSING (e.g. %s).",
                self.model_id,
                modality,
                matched,
                total,
                len(missing),
                list(missing)[:5],
            )
        if unexpected:
            logger.info(
                "%s/%s: %d checkpoint keys unused (e.g. %s).",
                self.model_id,
                modality,
                len(unexpected),
                list(unexpected)[:5],
            )
        # A handful of leftover head/projection keys is normal; a large
        # fraction of the encoder failing to match means the architecture or
        # the key mapping is wrong, and the resulting embeddings would be
        # garbage. Refuse rather than serve nonsense.
        if total and len(missing) / total > 0.05:
            logger.error(
                "%s/%s: refusing to serve — %d of %d encoder tensors are "
                "uninitialized (>5%%). Architecture or key mapping is wrong.",
                self.model_id,
                modality,
                len(missing),
                total,
            )
            return None
        logger.info(
            "%s/%s: encoder tensors matched %d/%d (missing=%d, unused_ckpt_keys=%d).",
            self.model_id,
            modality,
            matched,
            total,
            len(missing),
            len(unexpected),
        )
        return encoder

    def _extract_encoder_state(self, raw: Any) -> dict[str, Any]:
        """Dig the encoder tensors out of the published checkpoint layout.

        Driven entirely by ``spec.encoder_state_key`` (the dict key the
        tensors nest under, e.g. VisionFM's ``visionfm_state_dict``) and
        ``spec.encoder_key_prefix`` (the subtree to select, e.g. HRVRL's
        ``sn_unet.``). Both are verified facts about the actual files, so a
        mismatch is raised rather than guessed around.
        """
        state = raw
        state_key = self.spec.encoder_state_key
        if state_key:
            if not isinstance(state, dict) or state_key not in state:
                available = sorted(state)[:10] if isinstance(state, dict) else type(state)
                raise ValueError(
                    f"encoder_state_key '{state_key}' not in checkpoint "
                    f"(available: {available})"
                )
            state = state[state_key]
        if not isinstance(state, dict):
            raise ValueError(f"unrecognized encoder checkpoint format: {type(state)}")

        prefix = self.spec.encoder_key_prefix
        if prefix:
            selected = {
                name[len(prefix) :]: tensor
                for name, tensor in state.items()
                if name.startswith(prefix)
            }
            if not selected:
                raise ValueError(
                    f"no checkpoint keys carry encoder_key_prefix '{prefix}' "
                    f"(sample: {sorted(state)[:5]})"
                )
            return selected

        cleaned: dict[str, Any] = {}
        for name, tensor in state.items():
            for wrapper in WRAPPER_PREFIXES:
                if name.startswith(wrapper):
                    name = name[len(wrapper) :]
                    break
            cleaned[name] = tensor
        return cleaned

    def _load_head(self, modality: str, encoder: Any) -> LoadedHead | None:
        """Load a trained head for ``modality``, or None if there is none.

        Published heads (``spec.heads``) are preferred; otherwise a locally
        fine-tuned head at ``spec.head_file``. Never fabricates one.
        """
        published = self.spec.resolve_head(modality, self.head_override)
        if published is not None:
            head = self._load_published_head(published)
            if head is not None:
                return head
            # A declared-but-unloadable published head is a real failure; do
            # not silently fall through to a differently-trained head.
            return None
        return self._load_local_head(modality)

    def _load_published_head(self, head_spec) -> LoadedHead | None:
        torch = self._torch
        path = self.settings.weights_dir / head_spec.file
        if not path.exists():
            logger.warning(
                "%s: published head '%s' missing at %s.",
                self.model_id,
                head_spec.head_id,
                path,
            )
            return None
        try:
            raw = torch.load(path, map_location="cpu", weights_only=False)
            state = raw
            if head_spec.state_key:
                if not isinstance(raw, dict) or head_spec.state_key not in raw:
                    available = sorted(raw)[:10] if isinstance(raw, dict) else type(raw)
                    raise ValueError(
                        f"head state_key '{head_spec.state_key}' not in checkpoint "
                        f"(available: {available})"
                    )
                state = raw[head_spec.state_key]
            state = {
                name[len("module.") :] if name.startswith("module.") else name: tensor
                for name, tensor in state.items()
            }
            module, out_features = self._build_head_from_state(state)
        except Exception:
            logger.exception(
                "%s: failed to load published head '%s'.",
                self.model_id,
                head_spec.head_id,
            )
            return None

        # HARD CHECK: the head's real output width must equal the declared
        # label space, or logit i would be read as the wrong condition.
        if out_features != head_spec.num_classes:
            logger.error(
                "%s: refusing head '%s' — checkpoint emits %d logits but "
                "registry.yaml declares %d native labels %s. Reading these "
                "logits against that label space would mislabel findings.",
                self.model_id,
                head_spec.head_id,
                out_features,
                head_spec.num_classes,
                list(head_spec.native_labels),
            )
            return None

        if not head_spec.label_order_verified:
            logger.warning(
                "%s: head '%s' has label_order_verified=false — the mapping "
                "from logit index to condition is NOT confirmed against the "
                "published checkpoint. Treat its labels as provisional.",
                self.model_id,
                head_spec.head_id,
            )
        logger.info(
            "%s: published head '%s' loaded (%d classes) from %s.",
            self.model_id,
            head_spec.head_id,
            out_features,
            head_spec.file,
        )
        return LoadedHead(
            module=module,
            head_id=head_spec.head_id,
            labels=list(head_spec.native_labels),
            label_map=dict(head_spec.label_map),
            source=head_spec.file,
        )

    def _build_head_from_state(self, state: dict[str, Any]) -> tuple[Any, int]:
        """Build a module matching a published head's state dict.

        VisionFM's published classifiers are a single linear layer over the
        concatenated CLS tokens. The weight tensor is found by shape rather
        than by a hardcoded name so a differently-named module still works.
        """
        torch = self._torch
        weight_name = None
        for name, tensor in state.items():
            if name.endswith("weight") and getattr(tensor, "ndim", 0) == 2:
                weight_name = name
                break
        if weight_name is None:
            raise ValueError(
                f"no 2-D weight tensor in head state dict (keys: {sorted(state)[:10]})"
            )
        weight = state[weight_name]
        out_features, in_features = int(weight.shape[0]), int(weight.shape[1])
        if in_features != self.spec.embedding_dim:
            raise ValueError(
                f"head expects {in_features}-d input but spec.embedding_dim is "
                f"{self.spec.embedding_dim} (feature_mode={self.spec.feature_mode})"
            )
        bias_name = weight_name[: -len("weight")] + "bias"
        bias = state.get(bias_name)
        linear = torch.nn.Linear(in_features, out_features, bias=bias is not None)
        payload = {"weight": weight}
        if bias is not None:
            payload["bias"] = bias
        linear.load_state_dict(payload)
        return linear, out_features

    def _load_local_head(self, modality: str) -> LoadedHead | None:
        """A head trained locally by scripts/finetune.py over canonical labels."""
        torch = self._torch
        if not self.spec.head_file:
            return None
        path = self.settings.weights_dir / self.spec.head_file
        if not path.exists():
            logger.info(
                "%s: no locally fine-tuned head at %s (run scripts/finetune.py).",
                self.model_id,
                path,
            )
            return None
        try:
            checkpoint = torch.load(path, map_location="cpu", weights_only=False)
            state = checkpoint
            key = self.spec.head_state_key or "state_dict"
            if isinstance(checkpoint, dict) and key in checkpoint:
                state = checkpoint[key]
            labels = list(
                checkpoint.get("labels", self.spec.native_labels)
                if isinstance(checkpoint, dict)
                else self.spec.native_labels
            )
            module, out_features = self._build_head_from_state(state)
        except Exception:
            logger.exception(
                "%s: failed to load fine-tuned head %s.", self.model_id, self.spec.head_file
            )
            return None

        if out_features != len(labels):
            logger.error(
                "%s: refusing fine-tuned head — %d logits vs %d labels.",
                self.model_id,
                out_features,
                len(labels),
            )
            return None
        logger.info(
            "%s: locally fine-tuned head loaded (%d classes) from %s.",
            self.model_id,
            out_features,
            self.spec.head_file,
        )
        return LoadedHead(
            module=module,
            head_id="local_finetune",
            labels=labels,
            label_map=dict(self.spec.label_map),
            source=self.spec.head_file,
        )

    # -- inference ----------------------------------------------------------

    def _preprocess(self, image: Image.Image, modality: str) -> Any:
        size = self.spec.input_size
        if modality == "fundus":
            framed = prepare_fundus(image, size, mode=self.spec.preprocess)
        else:
            framed = image.convert("RGB").resize((size, size), Image.BILINEAR)
        norm = self.spec.normalization_for(modality)
        pixels = np.asarray(framed, dtype=np.float32) / 255.0
        pixels = (pixels - np.asarray(norm.mean, dtype=np.float32)) / np.asarray(
            norm.std, dtype=np.float32
        )
        return self._torch.from_numpy(pixels.transpose(2, 0, 1)).unsqueeze(0)

    def predict(self, image: Image.Image, modality: str) -> AdapterResult:
        encoder = self._encoders.get(modality)
        head = self._heads.get(modality)
        if encoder is None or head is None:
            raise RuntimeError(
                f"{self.model_id}: no real encoder/head for modality '{modality}' "
                f"(predict() called before a successful load()?)"
            )
        torch = self._torch
        tensor = self._preprocess(image, modality)

        with torch.inference_mode():
            features = self._embed(encoder, tensor)
            if features.shape[-1] != self.spec.embedding_dim:
                raise RuntimeError(
                    f"{self.model_id}: embedding is {features.shape[-1]}-d but spec "
                    f"declares {self.spec.embedding_dim}-d"
                )
            logits = head.module(features)
            probs = torch.softmax(logits / float(self.spec.temperature), dim=-1)[0]

        native = {label: float(p) for label, p in zip(head.labels, probs.tolist())}
        canonical = map_to_canonical(native, head.label_map)
        heatmap = self._saliency(encoder, head, tensor, int(probs.argmax()))
        return AdapterResult(probabilities=canonical, heatmap=heatmap)

    # -- explainability -----------------------------------------------------

    def _saliency_method(self) -> str:
        return saliency_method_for(self.spec.arch, has_head=bool(self._heads))

    def _saliency(
        self, encoder: Any, head: LoadedHead, tensor: Any, class_index: int
    ) -> np.ndarray | None:
        """Route to the explanation method that actually applies to this arch."""
        method = self._saliency_method()
        try:
            if method == "attention_rollout":
                from ..explain.attention import attention_rollout

                return attention_rollout(encoder, tensor)
            if method in ("grad_cam", "activation_cam"):
                return self._conv_saliency(encoder, head, tensor, class_index, method)
        except Exception:
            logger.exception(
                "%s: %s failed; returning no heatmap.", self.model_id, method
            )
        return None

    def _conv_saliency(
        self,
        encoder: Any,
        head: LoadedHead,
        tensor: Any,
        class_index: int,
        method: str,
    ) -> np.ndarray | None:
        from ..explain.cam import activation_cam, grad_cam

        torch = self._torch
        size = self.spec.input_size

        if method == "activation_cam":
            with torch.inference_mode():
                feature_map = self._feature_map(encoder, tensor)
            if feature_map is None:
                return None
            return activation_cam(feature_map, size)

        # Grad-CAM needs gradients, so no inference_mode here.
        with torch.enable_grad():
            feature_map = self._feature_map(encoder, tensor)
            if feature_map is None:
                return None
            feature_map.retain_grad()
            pooled = feature_map.mean(dim=(2, 3))
            logits = head.module(pooled)
            score = logits[0, class_index]
            return grad_cam(feature_map, score, size)
