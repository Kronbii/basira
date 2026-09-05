#!/usr/bin/env python3
"""Check the real-model stack: do the encoders load, and can the council diagnose?

    .venv-models/bin/python scripts/verify_weights.py
    .venv-models/bin/python scripts/verify_weights.py --image /path/to/fundus.jpg

Run this FIRST when picking the project up, or after touching weights, adapters or the
registry. For every council member it reports whether the encoder loads (with exact
state-dict key match counts — a silent partial load is the failure mode that produces
confident nonsense), the embedding shape, CPU latency, and whether a trained head exists.

Exit code 0 if every member either serves real predictions or degrades honestly to the
mock; 1 if a member is misconfigured (encoder present but broken, dimension mismatch,
label-space mismatch).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_ROOT))

from service.config import get_settings  # noqa: E402
from service.registry import REAL_ADAPTER_CLASSES, Registry  # noqa: E402


def synthetic_fundus(size: int = 1024):
    """A crude but structurally fundus-like image: disc, optic disc, radial vessels."""
    import math

    from PIL import Image, ImageDraw

    image = Image.new("RGB", (size, size), "black")
    draw = ImageDraw.Draw(image)
    margin = size // 16
    draw.ellipse([margin, margin, size - margin, size - margin], fill=(150, 55, 20))
    cx, cy = int(size * 0.63), int(size * 0.5)
    disc = size // 20
    draw.ellipse([cx - disc, cy - disc, cx + disc, cy + disc], fill=(230, 180, 90))
    for angle in range(0, 360, 24):
        radians = math.radians(angle)
        draw.line(
            [(cx, cy), (cx + size * 0.38 * math.cos(radians), cy + size * 0.38 * math.sin(radians))],
            fill=(105, 25, 18),
            width=max(2, size // 160),
        )
    return image


def check_member(spec, image, verbose: bool) -> dict:
    """Load one member's encoder + head exactly as the service would."""
    import torch

    settings = get_settings()
    row: dict = {"model_id": spec.model_id, "arch": spec.arch, "status": "?", "notes": []}

    real_cls = REAL_ADAPTER_CLASSES.get(spec.model_id)
    if real_cls is None:
        row["status"] = "mock-only"
        row["notes"].append("no real adapter registered")
        return row

    encoder_path = settings.weights_dir / spec.encoder_file
    row["encoder_file"] = spec.encoder_file
    if not encoder_path.exists():
        row["status"] = "no encoder"
        row["notes"].append(f"missing {encoder_path.name} — run scripts/download_weights.py")
        return row
    row["encoder_mb"] = round(encoder_path.stat().st_size / 1e6, 1)

    adapter = real_cls(spec, settings)
    adapter._torch = torch  # noqa: SLF001
    modality = spec.modalities[0]

    try:
        encoder = adapter._load_encoder(modality)  # noqa: SLF001
    except Exception as exc:  # noqa: BLE001
        row["status"] = "ENCODER ERROR"
        row["notes"].append(f"{type(exc).__name__}: {exc}")
        return row
    if encoder is None:
        row["status"] = "ENCODER FAILED"
        row["notes"].append("adapter._load_encoder returned None (see log above)")
        return row
    encoder.eval()

    try:
        tensor = adapter._preprocess(image, modality)  # noqa: SLF001
        with torch.inference_mode():
            adapter._embed(encoder, tensor)  # warm-up  # noqa: SLF001
            started = time.perf_counter()
            features = adapter._embed(encoder, tensor)  # noqa: SLF001
            latency_ms = (time.perf_counter() - started) * 1000
    except Exception as exc:  # noqa: BLE001
        row["status"] = "FORWARD ERROR"
        row["notes"].append(f"{type(exc).__name__}: {exc}")
        return row

    row["embedding"] = tuple(features.shape)
    row["latency_ms"] = round(latency_ms)
    if features.shape[-1] != spec.embedding_dim:
        row["status"] = "DIM MISMATCH"
        row["notes"].append(
            f"encoder emits {features.shape[-1]}-d but registry declares {spec.embedding_dim}-d"
        )
        return row

    head = adapter._load_head(modality, encoder)  # noqa: SLF001
    if head is None:
        row["status"] = "encoder-only"
        row["notes"].append(
            f"no trained head — run: scripts/finetune.py --model {spec.model_id} "
            "(service serves the deterministic mock meanwhile)"
        )
        return row

    row["head"] = head.head_id
    row["classes"] = len(head.labels)
    try:
        with torch.inference_mode():
            probabilities = torch.softmax(
                head.module(features) / float(spec.temperature or 1.0), dim=-1
            )[0]
        top = int(probabilities.argmax())
        row["sample_prediction"] = f"{head.labels[top]} p={float(probabilities[top]):.3f}"
        row["status"] = "REAL"
    except Exception as exc:  # noqa: BLE001
        row["status"] = "HEAD ERROR"
        row["notes"].append(f"{type(exc).__name__}: {exc}")
    if verbose:
        row["labels"] = head.labels
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--image", type=Path, help="fundus image to test with (default: synthetic)")
    parser.add_argument("--models", nargs="*", help="limit to these model_ids")
    parser.add_argument("-v", "--verbose", action="store_true", help="show adapter logs and labels")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.ERROR,
        format="    %(levelname)s %(message)s",
    )

    try:
        import torch  # noqa: F401
    except ImportError:
        print(
            "torch is not installed in this interpreter.\n"
            "Real models need the models venv:\n"
            "    ml/.venv-models/bin/python scripts/verify_weights.py\n"
            "(create it: python -m venv .venv-models && .venv-models/bin/pip install "
            "-r requirements-models.txt -r requirements.txt)"
        )
        return 1

    settings = get_settings()
    print(f"weights dir: {settings.weights_dir}")
    if args.image:
        from PIL import Image

        image = Image.open(args.image).convert("RGB")
        print(f"test image : {args.image} {image.size}")
    else:
        image = synthetic_fundus()
        print("test image : synthetic fundus (1024x1024)")
    print()

    registry = Registry.load()
    specs = [s for s in registry.specs if not args.models or s.model_id in args.models]
    rows = [check_member(spec, image, args.verbose) for spec in specs]

    width = max(len(r["model_id"]) for r in rows)
    broken = []
    for row in rows:
        status = row["status"]
        detail = ""
        if status == "REAL":
            detail = (
                f"embedding={row['embedding']} {row['latency_ms']}ms  "
                f"head={row['head']} ({row['classes']} classes)  -> {row['sample_prediction']}"
            )
        elif status == "encoder-only":
            detail = f"embedding={row['embedding']} {row['latency_ms']}ms  head=MISSING"
        elif "encoder_mb" in row:
            detail = f"encoder {row['encoder_mb']} MB"
        print(f"  {row['model_id']:<{width}}  {status:<14} {detail}")
        for note in row["notes"]:
            print(f"  {'':<{width}}  {'':<14} {note}")
        if status not in ("REAL", "encoder-only", "no encoder", "mock-only"):
            broken.append(row["model_id"])

    real = [r for r in rows if r["status"] == "REAL"]
    print(
        f"\n{len(real)}/{len(rows)} members serve REAL predictions; "
        f"{sum(1 for r in rows if r['status'] == 'encoder-only')} encoder-only; "
        f"{sum(1 for r in rows if r['status'] == 'no encoder')} without weights."
    )
    if len(real) < 2:
        print(
            "NOTE: the council needs ≥2 real members before agreement/verdict numbers mean "
            "anything — with fewer, every case is trivially 'unanimous'."
        )
    if real:
        print(
            "REMINDER: these encoders are non-commercially licensed — development and "
            "research only (docs/RESEARCH.md §1, docs/licensing/)."
        )
    if broken:
        print(f"\nMISCONFIGURED: {', '.join(broken)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
