"""Fundus image preparation: FOV crop, resize, RGB conversion."""

from __future__ import annotations

import numpy as np
from PIL import Image

from .quality import detect_fov_circle


def crop_to_fov(image: Image.Image) -> Image.Image:
    """Crop to the bounding box of the fundus field-of-view circle.

    Returns the image unchanged when no circular FOV is detected.
    """
    gray = np.asarray(image.convert("L"))
    circle = detect_fov_circle(gray)
    if circle is None:
        return image

    cx, cy, radius = circle
    margin = max(2, int(0.02 * radius))
    reach = radius + margin
    left = max(0, cx - reach)
    top = max(0, cy - reach)
    right = min(image.width, cx + reach)
    bottom = min(image.height, cy + reach)
    if right - left < 8 or bottom - top < 8:
        return image
    return image.crop((left, top, right, bottom))


def pad_to_square(image: Image.Image) -> Image.Image:
    """Centre the image on a black square canvas of side max(w, h).

    Unlike a resize this preserves aspect ratio, so a wide fundus photograph
    is not horizontally squashed. HRVRL's published preprocessing pads to
    square before resizing.
    """
    width, height = image.size
    side = max(width, height)
    if width == height:
        return image
    canvas = Image.new(image.mode, (side, side), 0)
    canvas.paste(image, ((side - width) // 2, (side - height) // 2))
    return canvas


def prepare_fundus(
    image: Image.Image, input_size: int, mode: str = "fov_crop"
) -> Image.Image:
    """Frame a fundus image and resize it to ``input_size`` square RGB.

    ``mode`` selects the framing step, per the model's published recipe:

    * ``fov_crop``   — crop to the field-of-view circle's bounding box, then
      resize (the FOV bounding box is already square-ish, so distortion is
      negligible). Used by RETFound-Green and VisionFM.
    * ``square_pad`` — FOV-crop, then pad to square before resizing, so the
      aspect ratio is preserved exactly. Used by HRVRL.
    """
    framed = crop_to_fov(image)
    if mode == "square_pad":
        framed = pad_to_square(framed)
    elif mode != "fov_crop":
        raise ValueError(f"unknown fundus preprocess mode: {mode!r}")
    return framed.convert("RGB").resize((input_size, input_size), Image.BILINEAR)
