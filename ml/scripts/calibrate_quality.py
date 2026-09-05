#!/usr/bin/env python3
"""Re-derive the quality gate's blur threshold from real images.

    python scripts/calibrate_quality.py                          # use data/datasets
    python scripts/calibrate_quality.py --images /path/to/clinic-exports --limit 300

Why this exists: the blur metric (variance of the Laplacian) has no absolute
meaning — it shifts with camera, resolution and preprocessing. The shipped
threshold was calibrated against real clinical fundus images, and a wrong
threshold is a trust bug in the field: telling a doctor that a perfectly good
image is "blurred" is worse than saying nothing. Re-run this whenever a clinic
brings a new camera, then update MIN_LAPLACIAN_VARIANCE in
service/preprocessing/quality.py with the printed recommendation.

The method: measure sharpness on real images, then on Gaussian-blurred copies of
those same images (mild and heavy), and pick the threshold that separates them —
zero false positives on real images first, blur recall second.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

ML_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_ROOT))

from service.config import get_settings  # noqa: E402
from service.preprocessing.quality import (  # noqa: E402
    MIN_LAPLACIAN_VARIANCE,
    sharpness_score,
)

SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}
MILD_BLUR = ((7, 7), 1.5)
HEAVY_BLUR = ((15, 15), 5.0)
CANDIDATES = (2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 16.0)


def collect(root: Path, limit: int) -> list[Path]:
    if root.is_file():
        return [root]
    found = [p for p in sorted(root.rglob("*")) if p.suffix.lower() in SUFFIXES]
    if len(found) > limit:  # even stride so all classes/folders are represented
        step = len(found) / limit
        found = [found[int(i * step)] for i in range(limit)]
    return found


def describe(name: str, values: np.ndarray) -> None:
    print(
        f"  {name:<16} n={len(values):<5} min={values.min():8.2f} "
        f"p5={np.percentile(values, 5):8.2f} median={np.median(values):8.2f} "
        f"max={values.max():8.2f}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument(
        "--images", type=Path, default=None,
        help="directory of real, in-focus images (default: DATA_DIR/datasets)",
    )
    parser.add_argument("--limit", type=int, default=200, help="max images to sample")
    parser.add_argument(
        "--blur-sample", type=int, default=60,
        help="how many images to also blur synthetically for the negative class",
    )
    args = parser.parse_args()

    root = args.images or (get_settings().data_dir / "datasets")
    paths = collect(root, args.limit)
    if not paths:
        raise SystemExit(f"no images found under {root}")
    print(f"sampling {len(paths)} images from {root}\n")

    real, mild, heavy = [], [], []
    unreadable = 0
    for index, path in enumerate(paths):
        image = cv2.imread(str(path))
        if image is None:
            unreadable += 1
            continue
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        real.append(sharpness_score(gray))
        if index < args.blur_sample:
            mild.append(sharpness_score(cv2.GaussianBlur(gray, *MILD_BLUR)))
            heavy.append(sharpness_score(cv2.GaussianBlur(gray, *HEAVY_BLUR)))

    if unreadable:
        print(f"  ({unreadable} files could not be decoded and were skipped)")
    real_a, mild_a, heavy_a = np.array(real), np.array(mild), np.array(heavy)

    print("sharpness (variance of Laplacian, resolution-normalized):")
    describe("real (sharp)", real_a)
    describe("mild blur", mild_a)
    describe("heavy blur", heavy_a)

    print(f"\nthreshold sweep (current shipped value: {MIN_LAPLACIAN_VARIANCE}):")
    best = None
    for threshold in CANDIDATES:
        false_pos = float((real_a < threshold).mean())
        caught_heavy = float((heavy_a < threshold).mean())
        caught_mild = float((mild_a < threshold).mean())
        marker = "  <-- current" if threshold == MIN_LAPLACIAN_VARIANCE else ""
        print(
            f"  {threshold:5.1f}: flags {false_pos:6.1%} of real images, "
            f"catches {caught_heavy:6.1%} heavy / {caught_mild:6.1%} mild blur{marker}"
        )
        # Prefer zero false positives; among those, catch the most blur.
        score = (false_pos == 0.0, caught_mild + caught_heavy)
        if best is None or score > best[0]:
            best = (score, threshold, false_pos, caught_mild, caught_heavy)

    _, threshold, false_pos, caught_mild, caught_heavy = best
    print(
        f"\nRECOMMENDATION: MIN_LAPLACIAN_VARIANCE = {threshold}"
        f"  ({false_pos:.1%} false positives on real images, "
        f"{caught_heavy:.0%} heavy / {caught_mild:.0%} mild blur caught)"
    )
    if threshold != MIN_LAPLACIAN_VARIANCE:
        print("  -> differs from the shipped value; update quality.py and its comment.")
    else:
        print("  -> matches the shipped value; no change needed.")
    print(
        "\nNote: synthetic Gaussian blur approximates defocus, not motion blur or "
        "media opacity. Validate against genuinely poor clinic captures when you have them."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
