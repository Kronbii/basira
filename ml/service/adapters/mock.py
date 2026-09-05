"""Deterministic mock council members, used whenever real weights are absent.

Design
------
Every mock decision is a pure function of the image's decoded pixel bytes and
the model id — the same image always produces the same council output, across
process restarts and machines.

Mechanism:

1. A hidden "ground truth" label is derived from sha256(pixel bytes) alone,
   so it is identical for every model looking at the same image.
2. The same image-level hash also decides a council scenario:
   ~80% of images every model targets the truth (unanimous),
   ~15% exactly one model dissents to a different label (majority),
   ~5%  every model targets a different label (full split).
3. Each model then samples its probability vector from a Dirichlet-style draw
   concentrated on its target label, using an RNG seeded with
   sha256(pixel bytes + model_id) and a model-specific noise level from the
   registry — so the three doctors never report identical numbers.

The winning probability always lands in [0.505, 0.88] (within the plausible
0.45–0.9 band) and the vector sums to 1.

Heatmaps are 2–3 gaussian blobs placed deterministically from the hash inside
the central fundus-disc area.
"""

from __future__ import annotations

import hashlib

import numpy as np
from PIL import Image

from ..labels import CANONICAL_LABELS
from .base import AdapterResult, BaseAdapter

# Probability of each council scenario, decided per image.
P_SPLIT = 0.05
P_DISSENT = 0.15

# Prior over hidden ground-truth labels (aligned with CANONICAL_LABELS order).
TRUTH_PRIOR = np.array([0.30, 0.12, 0.13, 0.08, 0.06, 0.10, 0.10, 0.06, 0.05])

HEATMAP_SIZE = 224
# Blobs stay within this radius (fraction of image size) of the center, i.e.
# inside a typical fundus field of view.
HEATMAP_MAX_OFFSET = 0.36


def _seed_from(data: bytes) -> int:
    return int.from_bytes(hashlib.sha256(data).digest()[:8], "big")


class MockAdapter(BaseAdapter):
    """Deterministic stand-in for one council member."""

    def __init__(
        self,
        spec,
        council_index: int,
        council_size: int,
        encoder_only: bool = False,
    ) -> None:
        super().__init__(spec)
        self.council_index = council_index
        self.council_size = council_size
        # Set by the registry when the real encoder loaded but no trained head
        # was available — reported by /v1/models, never used for prediction.
        self._encoder_only = encoder_only

    @property
    def stub(self) -> bool:
        return True

    @property
    def encoder_only(self) -> bool:
        return self._encoder_only

    def load(self) -> bool:
        return True

    def predict(self, image: Image.Image, modality: str) -> AdapterResult:
        pixel_bytes = image.convert("RGB").tobytes()
        target = self._target_label(pixel_bytes)
        rng = np.random.default_rng(_seed_from(pixel_bytes + self.model_id.encode()))
        probabilities = self._sample_probabilities(rng, target)
        heatmap = self._sample_heatmap(rng)
        return AdapterResult(probabilities=probabilities, heatmap=heatmap)

    # -- internals ----------------------------------------------------------

    def _target_label(self, pixel_bytes: bytes) -> str:
        """The label this model argmaxes on, per the image-level scenario.

        All draws come from the image-only RNG in a fixed order so every
        council member reconstructs the identical scenario independently.
        """
        rng = np.random.default_rng(_seed_from(pixel_bytes))
        n_labels = len(CANONICAL_LABELS)
        truth_idx = int(rng.choice(n_labels, p=TRUTH_PRIOR))
        scenario = float(rng.random())
        dissenter = int(rng.integers(0, self.council_size))
        alternatives = [i for i in range(n_labels) if i != truth_idx]
        dissent_idx = int(rng.choice(alternatives))
        split_idxs = rng.choice(n_labels, size=self.council_size, replace=False)

        if scenario < P_SPLIT:
            return CANONICAL_LABELS[int(split_idxs[self.council_index])]
        if scenario < P_SPLIT + P_DISSENT and self.council_index == dissenter:
            return CANONICAL_LABELS[dissent_idx]
        return CANONICAL_LABELS[truth_idx]

    def _sample_probabilities(
        self, rng: np.random.Generator, target: str
    ) -> dict[str, float]:
        winner = 0.505 + 0.375 * float(rng.random())  # in [0.505, 0.88]
        noise = float(self.spec.mock_noise)
        rest = rng.dirichlet(np.full(len(CANONICAL_LABELS) - 1, 0.45 + noise))
        rest *= 1.0 - winner

        probabilities: dict[str, float] = {}
        rest_iter = iter(rest)
        for label in CANONICAL_LABELS:
            probabilities[label] = winner if label == target else float(next(rest_iter))
        total = sum(probabilities.values())
        return {label: value / total for label, value in probabilities.items()}

    def _sample_heatmap(self, rng: np.random.Generator) -> np.ndarray:
        size = HEATMAP_SIZE
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float64)
        center = size / 2.0
        heat = np.zeros((size, size), dtype=np.float64)

        n_blobs = 2 + int(rng.integers(0, 2))  # 2 or 3
        for _ in range(n_blobs):
            angle = float(rng.uniform(0.0, 2.0 * np.pi))
            dist = float(rng.uniform(0.0, HEATMAP_MAX_OFFSET * size))
            cx = center + dist * np.cos(angle)
            cy = center + dist * np.sin(angle)
            sigma = float(rng.uniform(0.05, 0.12)) * size
            amplitude = float(rng.uniform(0.55, 1.0))
            heat += amplitude * np.exp(
                -((xx - cx) ** 2 + (yy - cy) ** 2) / (2.0 * sigma**2)
            )

        peak = heat.max()
        if peak > 0:
            heat /= peak
        return np.clip(heat, 0.0, 1.0).astype(np.float32)
