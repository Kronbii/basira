"""Quality-gate tests on generated images."""

from __future__ import annotations

from PIL import Image, ImageFilter

from service.preprocessing.quality import (
    GRADEABLE_THRESHOLD,
    detect_fov_circle,
    evaluate_quality,
)
from tests.conftest import make_synthetic_fundus, png_bytes

import numpy as np


def test_black_image_fails() -> None:
    black = Image.new("RGB", (512, 512), (0, 0, 0))
    result = evaluate_quality(png_bytes(black), "fundus")
    assert result.gradeable is False
    assert result.score < GRADEABLE_THRESHOLD
    assert result.issues


def test_synthetic_fundus_passes() -> None:
    result = evaluate_quality(png_bytes(make_synthetic_fundus()), "fundus")
    assert result.gradeable is True
    assert result.score >= 0.7
    assert "no fundus field of view detected" not in result.issues


def test_undecodable_bytes_fail() -> None:
    result = evaluate_quality(b"definitely not an image", "fundus")
    assert result.gradeable is False
    assert result.score == 0.0
    assert any("decode" in issue for issue in result.issues)


def test_low_resolution_flagged() -> None:
    small = make_synthetic_fundus(size=128)
    result = evaluate_quality(png_bytes(small), "fundus")
    assert any("resolution" in issue for issue in result.issues)


def test_blur_flagged() -> None:
    blurred = make_synthetic_fundus().filter(ImageFilter.GaussianBlur(radius=12))
    result = evaluate_quality(png_bytes(blurred), "fundus")
    assert any("blur" in issue for issue in result.issues)


def test_sharp_image_not_flagged_as_blurred() -> None:
    """A sharp capture must never be called blurred — the regression that shipped
    a native-resolution threshold flagged 92% of real clinical images."""
    result = evaluate_quality(png_bytes(make_synthetic_fundus()), "fundus")
    assert not any("blur" in issue for issue in result.issues)


def test_sharpness_is_resolution_normalized() -> None:
    """The same picture at two sizes must score comparably, so the threshold keeps
    its meaning across cameras and upload sizes."""
    from service.preprocessing.quality import sharpness_score

    fundus = make_synthetic_fundus()
    large = np.asarray(fundus.convert("L"))
    small = np.asarray(fundus.resize((fundus.width // 2, fundus.height // 2)).convert("L"))
    big_score, small_score = sharpness_score(large), sharpness_score(small)
    assert big_score > 0 and small_score > 0
    assert 0.4 < (small_score / big_score) < 2.5, (big_score, small_score)


def test_uniform_gray_has_no_fov() -> None:
    gray = Image.new("RGB", (512, 512), (128, 128, 128))
    result = evaluate_quality(png_bytes(gray), "fundus")
    assert "no fundus field of view detected" in result.issues


def test_oct_skips_fov_check() -> None:
    gray = Image.new("RGB", (512, 512), (128, 128, 128))
    result = evaluate_quality(png_bytes(gray), "oct")
    assert "no fundus field of view detected" not in result.issues


def test_detect_fov_circle_on_synthetic_fundus() -> None:
    image = make_synthetic_fundus(size=512)
    gray = np.asarray(image.convert("L"))
    circle = detect_fov_circle(gray)
    assert circle is not None
    cx, cy, radius = circle
    # FOV disc is centered with radius ~0.46 * size.
    assert abs(cx - 256) < 40
    assert abs(cy - 256) < 40
    assert 0.35 * 512 < radius < 0.60 * 512


def test_score_within_bounds() -> None:
    for image in (
        Image.new("RGB", (64, 64), (0, 0, 0)),
        make_synthetic_fundus(),
        Image.new("RGB", (512, 512), (255, 255, 255)),
    ):
        result = evaluate_quality(png_bytes(image), "fundus")
        assert 0.0 <= result.score <= 1.0
