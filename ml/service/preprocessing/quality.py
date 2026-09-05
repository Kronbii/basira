"""Image quality gate for the analysis pipeline.

Checks (fundus): minimum resolution, brightness band, contrast, blur
(variance of Laplacian), and fundus field-of-view detection. Each failed
check subtracts a penalty from a starting score of 1.0; the image is
ungradeable only when the final score drops below GRADEABLE_THRESHOLD, so a
synthetic or atypical-but-sharp image with no detectable FOV circle is
penalized rather than hard-failed.
"""

from __future__ import annotations

import cv2
import numpy as np
from pydantic import BaseModel

MIN_SHORT_SIDE = 300  # pixels
BRIGHTNESS_MIN = 25.0  # mean gray level
BRIGHTNESS_MAX = 230.0
MIN_CONTRAST_STD = 18.0  # gray-level standard deviation
GRADEABLE_THRESHOLD = 0.35

# Blur: variance of the Laplacian, measured on a resolution-NORMALIZED copy.
# The raw metric scales with image size, so a fixed threshold on native pixels
# silently changes meaning between a 4000px camera export and a 1024px upload.
# Calibrated (scripts/calibrate_quality.py) on 150 real clinical fundus images vs
# Gaussian-blurred copies of the same images, short side normalized to 512:
#     real (sharp)  min 4.32  p5 12.25  median 31.39
#     mild blur     min 1.88  p5  2.27  median  4.30
#     heavy blur    min 0.81  p5  0.87  median  1.22
# At 4.0: 0% of real images flagged, 100% of heavy blur caught. Chosen over a
# higher, blur-greedier value because this issue is advisory (PENALTY_BLUR alone
# never makes an image ungradeable) and wrongly telling a clinician that a good
# capture is blurred costs more trust than letting mild defocus through — the
# models tolerate mild defocus. Re-run the script when a clinic adds a camera.
SHARPNESS_NORM_SHORT_SIDE = 512
MIN_LAPLACIAN_VARIANCE = 4.0

# Field-of-view circle detection (fundus only).
FOV_MIN_AREA_FRACTION = 0.10  # circle must cover at least this image fraction
FOV_MIN_CIRCULARITY = 0.55  # 4*pi*area / perimeter^2 of the largest contour
# A true disc fills ~100% of its minimum enclosing circle; a full-frame
# rectangle (no dark surround) fills only ~64%, so this rejects frame-shaped
# blobs that the circularity metric alone would let through.
FOV_MIN_ENCLOSING_FILL = 0.72
FOV_BINARY_THRESHOLD = 12  # gray level separating fundus disc from black surround

PENALTY_DECODE = 1.00
PENALTY_RESOLUTION = 0.50
PENALTY_BRIGHTNESS = 0.30
PENALTY_CONTRAST = 0.25
PENALTY_BLUR = 0.25
PENALTY_NO_FOV = 0.15


class QualityResult(BaseModel):
    gradeable: bool
    score: float
    issues: list[str]


def sharpness_score(gray: np.ndarray) -> float:
    """Variance of the Laplacian at a normalized scale, so the value is comparable
    across cameras and upload sizes (see MIN_LAPLACIAN_VARIANCE for calibration)."""
    height, width = gray.shape[:2]
    scale = SHARPNESS_NORM_SHORT_SIDE / min(height, width)
    if scale < 1.0:
        gray = cv2.resize(
            gray, (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def detect_fov_circle(gray: np.ndarray) -> tuple[int, int, int] | None:
    """Locate the circular fundus field of view; returns (cx, cy, radius).

    Primary detector: largest bright contour on a low-threshold binarization,
    accepted when it is large and circular enough. Fallback: Hough circles.
    """
    height, width = gray.shape[:2]
    short_side = min(height, width)

    _, binary = cv2.threshold(gray, FOV_BINARY_THRESHOLD, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if contours:
        largest = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(largest)
        perimeter = cv2.arcLength(largest, closed=True)
        if perimeter > 0 and area / (height * width) >= FOV_MIN_AREA_FRACTION:
            circularity = 4.0 * np.pi * area / (perimeter**2)
            (cx, cy), radius = cv2.minEnclosingCircle(largest)
            enclosing_fill = area / (np.pi * radius**2) if radius > 0 else 0.0
            if circularity >= FOV_MIN_CIRCULARITY and enclosing_fill >= FOV_MIN_ENCLOSING_FILL:
                return int(cx), int(cy), int(radius)

    blurred = cv2.GaussianBlur(gray, (9, 9), 2)
    circles = cv2.HoughCircles(
        blurred,
        cv2.HOUGH_GRADIENT,
        dp=1.2,
        minDist=float(short_side),
        param1=80,
        param2=30,
        minRadius=int(0.25 * short_side),
        maxRadius=int(0.75 * short_side),
    )
    if circles is not None and len(circles[0]) > 0:
        cx, cy, radius = circles[0][0]
        return int(cx), int(cy), int(radius)
    return None


def evaluate_quality(image_bytes: bytes, modality: str) -> QualityResult:
    buffer = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if bgr is None:
        return QualityResult(
            gradeable=False,
            score=0.0,
            issues=["file could not be decoded as an image"],
        )

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape[:2]
    penalty = 0.0
    issues: list[str] = []

    if min(height, width) < MIN_SHORT_SIDE:
        penalty += PENALTY_RESOLUTION
        issues.append(
            f"resolution too low ({width}x{height}; short side must be >= {MIN_SHORT_SIDE}px)"
        )

    brightness = float(gray.mean())
    if brightness < BRIGHTNESS_MIN:
        penalty += PENALTY_BRIGHTNESS
        issues.append("image too dark (underexposed)")
    elif brightness > BRIGHTNESS_MAX:
        penalty += PENALTY_BRIGHTNESS
        issues.append("image too bright (overexposed)")

    contrast = float(gray.std())
    if contrast < MIN_CONTRAST_STD:
        penalty += PENALTY_CONTRAST
        issues.append("low contrast")

    if sharpness_score(gray) < MIN_LAPLACIAN_VARIANCE:
        penalty += PENALTY_BLUR
        issues.append("image appears blurred (low sharpness)")

    if modality == "fundus" and detect_fov_circle(gray) is None:
        penalty += PENALTY_NO_FOV
        issues.append("no fundus field of view detected")

    score = float(np.clip(1.0 - penalty, 0.0, 1.0))
    return QualityResult(
        gradeable=score >= GRADEABLE_THRESHOLD,
        score=round(score, 4),
        issues=issues,
    )
