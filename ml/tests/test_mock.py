"""Determinism and council-behavior tests for the mock adapters."""

from __future__ import annotations

import hashlib

import numpy as np
from PIL import Image

from service.registry import Registry
from service.labels import CANONICAL_LABELS
from tests.conftest import make_synthetic_fundus

REGISTRY = Registry.load()


def build_council():
    return [REGISTRY.make_mock(spec.model_id) for spec in REGISTRY.specs]


def tiny_image(index: int) -> Image.Image:
    """A deterministic 8x8 RGB image derived from an index (fast to hash)."""
    blob = (hashlib.sha256(f"case-{index}".encode()).digest() * 6)[: 8 * 8 * 3]
    return Image.frombytes("RGB", (8, 8), blob)


def test_same_image_same_output() -> None:
    adapter = build_council()[0]
    image = make_synthetic_fundus(seed=3)
    first = adapter.predict(image, "fundus")
    second = adapter.predict(image, "fundus")
    assert first.probabilities == second.probabilities
    assert np.array_equal(first.heatmap, second.heatmap)


def test_different_models_differ_on_same_image() -> None:
    council = build_council()
    image = make_synthetic_fundus(seed=4)
    outputs = [adapter.predict(image, "fundus").probabilities for adapter in council]
    assert outputs[0] != outputs[1]
    assert outputs[1] != outputs[2]


def test_different_images_differ() -> None:
    adapter = build_council()[0]
    a = adapter.predict(make_synthetic_fundus(seed=1), "fundus").probabilities
    b = adapter.predict(make_synthetic_fundus(seed=2), "fundus").probabilities
    assert a != b


def test_probabilities_are_plausible() -> None:
    council = build_council()
    for index in range(20):
        image = tiny_image(index)
        for adapter in council:
            probs = adapter.predict(image, "fundus").probabilities
            assert set(probs) == set(CANONICAL_LABELS)
            assert abs(sum(probs.values()) - 1.0) < 1e-6
            winner = max(probs.values())
            assert 0.45 <= winner <= 0.90
            assert all(value >= 0.0 for value in probs.values())


def test_council_scenario_distribution() -> None:
    """Across many images the council mostly agrees, sometimes one dissents,
    and rarely fully splits — deterministic, so these bounds are stable."""
    council = build_council()
    unanimous = dissent = split = 0
    n_cases = 300
    for index in range(n_cases):
        image = tiny_image(index)
        tops = [
            max(p := adapter.predict(image, "fundus").probabilities, key=p.__getitem__)
            for adapter in council
        ]
        distinct = len(set(tops))
        if distinct == 1:
            unanimous += 1
        elif distinct == 2:
            dissent += 1
        else:
            split += 1

    assert unanimous / n_cases >= 0.60
    assert 0.05 <= dissent / n_cases <= 0.30
    assert 0.005 <= split / n_cases <= 0.12


def test_hidden_truth_shared_across_models() -> None:
    """In the common agree scenario every model votes the same label; verify
    unanimity is the norm on a handful of synthetic fundus images."""
    council = build_council()
    unanimous = 0
    total = 10
    for seed in range(total):
        image = make_synthetic_fundus(size=128, seed=seed)
        tops = [
            max(p := adapter.predict(image, "fundus").probabilities, key=p.__getitem__)
            for adapter in council
        ]
        unanimous += len(set(tops)) == 1
    assert unanimous >= total // 2


def test_heatmap_shape_and_range() -> None:
    adapter = build_council()[1]
    heat = adapter.predict(make_synthetic_fundus(seed=6), "fundus").heatmap
    assert heat is not None
    assert heat.shape == (224, 224)
    assert float(heat.min()) >= 0.0
    assert float(heat.max()) <= 1.0
    assert float(heat.max()) > 0.5  # blobs are actually visible
