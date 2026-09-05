"""Render saliency maps as RGBA overlay PNGs under DATA_DIR/heatmaps/."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image

OUTPUT_SIZE = 448
# Values at or below the floor are fully transparent; opacity ramps above it.
ALPHA_FLOOR = 0.15
MAX_ALPHA = 220


def render_overlay(heat: np.ndarray, size: int = OUTPUT_SIZE) -> Image.Image:
    """Turn an HxW float map in [0, 1] into a red-to-yellow RGBA overlay.

    Low-salience regions are transparent so the overlay can sit directly on
    top of the source image in the UI.
    """
    values = np.clip(heat.astype(np.float32), 0.0, 1.0)
    if values.shape[0] != size or values.shape[1] != size:
        values = np.clip(
            cv2.resize(values, (size, size), interpolation=cv2.INTER_CUBIC), 0.0, 1.0
        )

    red = np.full_like(values, 255.0)
    green = values * 255.0  # 0 -> pure red, 1 -> yellow
    blue = np.zeros_like(values)
    ramp = np.clip((values - ALPHA_FLOOR) / (1.0 - ALPHA_FLOOR), 0.0, 1.0)
    alpha = np.where(values <= ALPHA_FLOOR, 0.0, ramp * MAX_ALPHA)

    rgba = np.stack([red, green, blue, alpha], axis=-1).astype(np.uint8)
    return Image.fromarray(rgba, mode="RGBA")


def save_heatmap(
    heat: np.ndarray, data_dir: Path, analysis_id: str, model_id: str
) -> str:
    """Save the overlay PNG and return its DATA_DIR-relative path."""
    relative = f"heatmaps/{analysis_id}/{model_id}.png"
    out_path = data_dir / relative
    out_path.parent.mkdir(parents=True, exist_ok=True)
    render_overlay(heat).save(out_path, format="PNG")
    return relative
