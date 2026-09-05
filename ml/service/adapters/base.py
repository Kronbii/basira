"""Adapter contract shared by every council member (real or mock)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image

if TYPE_CHECKING:  # pragma: no cover - import cycle guard for type checkers only
    from ..registry import ModelSpec


@dataclass
class AdapterResult:
    """One model's opinion about one image.

    ``probabilities`` is a full canonical-label distribution summing to 1.
    ``heatmap`` is an HxW float array in [0, 1] (higher = more salient), or
    None when the adapter cannot produce an explanation.
    """

    probabilities: dict[str, float]
    heatmap: np.ndarray | None = field(default=None)


class BaseAdapter(ABC):
    """A single council member."""

    def __init__(self, spec: "ModelSpec") -> None:
        self.spec = spec

    @property
    def model_id(self) -> str:
        return self.spec.model_id

    @property
    def display_name(self) -> str:
        return self.spec.display_name

    @property
    def version(self) -> str:
        return self.spec.version

    @property
    def modalities(self) -> list[str]:
        return list(self.spec.modalities)

    @property
    @abstractmethod
    def stub(self) -> bool:
        """True when this adapter serves mock predictions."""

    @property
    def encoder_only(self) -> bool:
        """True when the real encoder weights loaded but no trained head exists.

        Such a model can produce embeddings but must never produce a
        diagnosis, so it does not serve: the deterministic mock takes its seat
        and carries this flag so /v1/models can report "encoder loaded, head
        missing" rather than an undifferentiated "stub".
        """
        return False

    @property
    def head_id(self) -> str | None:
        """Identifier of the trained head being served, if any."""
        return None

    @abstractmethod
    def load(self) -> bool:
        """Prepare the adapter. Returns False when it cannot serve (e.g. the
        real weights are missing), in which case the registry substitutes the
        deterministic mock for this model_id."""

    @abstractmethod
    def predict(self, image: Image.Image, modality: str) -> AdapterResult:
        """Run inference on one image."""
