"""Shared fixtures and the synthetic-fundus generator."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

ML_ROOT = Path(__file__).resolve().parents[1]
if str(ML_ROOT) not in sys.path:
    sys.path.insert(0, str(ML_ROOT))

from service.config import get_settings  # noqa: E402


def make_synthetic_fundus(size: int = 512, seed: int = 0) -> Image.Image:
    """Draw a plausible fundus photograph: orange circular field of view on a
    black surround, a bright optic disc, and dark vessel arcades.

    ``seed`` nudges geometry so different seeds yield different pixel bytes
    (and therefore different deterministic mock outcomes).
    """
    image = Image.new("RGB", (size, size), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    center = size // 2
    radius = int(size * 0.46)
    jitter = seed % 7

    # Field of view disc with a subtle radial texture for contrast/sharpness.
    draw.ellipse(
        [center - radius, center - radius, center + radius, center + radius],
        fill=(186, 96, 28),
    )
    step = max(10, size // 20)
    for i, ring in enumerate(range(step, radius - 4, step)):
        shade = (160 - (i * 9) % 45, 78 - (i * 6) % 30, 22)
        draw.ellipse(
            [center - ring, center - ring, center + ring, center + ring],
            outline=shade,
            width=3,
        )

    # Optic disc (bright, nasal side).
    disc_x = center + int(0.45 * radius) + jitter
    disc_y = center - int(0.10 * radius) + jitter
    disc_r = int(0.16 * radius)
    draw.ellipse(
        [disc_x - disc_r, disc_y - disc_r, disc_x + disc_r, disc_y + disc_r],
        fill=(236, 204, 130),
    )

    # Vessel arcades curving away from the disc.
    vessel = (110, 34, 22)
    arc_r = int(radius * 0.85)
    box = [center - arc_r, center - arc_r + jitter, center + arc_r, center + arc_r]
    draw.arc(box, start=300, end=40, fill=vessel, width=6)
    draw.arc(box, start=320, end=60, fill=vessel, width=4)
    inner = int(radius * 0.55)
    draw.arc(
        [center - inner, center - inner - jitter, center + inner, center + inner],
        start=290,
        end=70,
        fill=vessel,
        width=4,
    )
    # Small branches.
    for k in range(4):
        x0 = disc_x - k * (size // 12)
        y0 = disc_y + k * (size // 16)
        draw.line([x0, y0, x0 - size // 8, y0 + size // 10 + jitter], fill=vessel, width=3)

    return image


def png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture()
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolated DATA_DIR and an EMPTY weights dir.

    Pointing WEIGHTS_DIR at an empty directory keeps the suite deterministic: it
    exercises stub mode identically on a bare CI box and on a dev machine that has
    the real (multi-hundred-MB, non-commercially licensed) checkpoints downloaded.
    Real-weight behaviour is covered separately by the real_weights_client fixture.
    """
    directory = tmp_path / "data"
    directory.mkdir()
    empty_weights = tmp_path / "weights"
    empty_weights.mkdir()
    monkeypatch.setenv("DATA_DIR", str(directory))
    monkeypatch.setenv("WEIGHTS_DIR", str(empty_weights))
    monkeypatch.delenv("ENABLED_MODELS", raising=False)
    get_settings.cache_clear()
    yield directory
    get_settings.cache_clear()


@pytest.fixture()
def real_weights_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A client pointed at the REAL ml/weights, skipped unless torch + a head exist.

    This is the only place the tests touch downloaded checkpoints, so the rest of the
    suite stays fast and hermetic.
    """
    pytest.importorskip("torch", reason="real-weights checks need the models venv")
    weights_dir = Path(__file__).resolve().parents[1] / "weights"
    if not any(weights_dir.glob("*_head.pt")):
        pytest.skip("no trained head in ml/weights (run scripts/finetune.py)")

    from fastapi.testclient import TestClient

    directory = tmp_path / "data"
    directory.mkdir()
    monkeypatch.setenv("DATA_DIR", str(directory))
    monkeypatch.setenv("WEIGHTS_DIR", str(weights_dir))
    monkeypatch.delenv("ENABLED_MODELS", raising=False)
    get_settings.cache_clear()

    from service.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client, directory
    get_settings.cache_clear()


@pytest.fixture()
def client(data_dir: Path):
    from fastapi.testclient import TestClient

    from service.main import create_app

    with TestClient(create_app()) as test_client:
        yield test_client
