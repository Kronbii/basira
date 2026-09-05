#!/usr/bin/env python3
"""Train a classification head for one council member (frozen-encoder linear probe).

    python scripts/finetune.py --model retfound_green
    python scripts/finetune.py --model hrvrl --datasets ddr idrid --epochs 60
    python scripts/finetune.py --model retfound_green --extract-only   # cache embeddings

Why linear probing: the encoders are frozen foundation models and this machine is
CPU-only. RETFound-Green's paper validates linear probing as the intended downstream
protocol, and it is what the serving adapters expect — a single ``nn.Linear`` over the
encoder embedding (see adapters/torch_backbone.py::_build_head_from_state).

The script deliberately reuses the SERVING adapter for both encoder construction and
preprocessing, so the pixels a head is trained on are the same pixels it will see in
production. Anything else silently degrades accuracy.

Data layout (produced by scripts/download_datasets.py):
    data/datasets/<dataset>/{train,val}/<canonical_label>/*.jpg

Output: ml/weights/<model_id>_head.pt containing {state_dict, labels, metadata}.
Requires the torch venv: ml/.venv-models/bin/python (see requirements-models.txt).

⚠️  Heads trained here are DEV artifacts, not clinical models. The encoders they sit on
are non-commercially licensed (docs/RESEARCH.md §1) and no prospective validation has
been done (PLAN.md M5). The saved metadata records this.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_ROOT))

from service.config import get_settings  # noqa: E402
from service.labels import CANONICAL_LABELS  # noqa: E402
from service.registry import REAL_ADAPTER_CLASSES, Registry  # noqa: E402

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


@dataclass(frozen=True)
class Sample:
    path: Path
    label: str
    dataset: str
    split: str


def discover(data_root: Path, datasets: list[str] | None) -> list[Sample]:
    """Walk data/datasets/<name>/<split>/<canonical_label>/*."""
    samples: list[Sample] = []
    if not data_root.exists():
        raise SystemExit(
            f"no dataset root at {data_root} — run scripts/download_datasets.py first"
        )
    for dataset_dir in sorted(p for p in data_root.iterdir() if p.is_dir()):
        name = dataset_dir.name
        if name.startswith("_") or (datasets and name not in datasets):
            continue
        for split in ("train", "val"):
            split_dir = dataset_dir / split
            if not split_dir.is_dir():
                continue
            for label_dir in sorted(p for p in split_dir.iterdir() if p.is_dir()):
                label = label_dir.name
                if label not in CANONICAL_LABELS:
                    print(f"  skipping non-canonical label folder {label_dir}")
                    continue
                for image in sorted(label_dir.iterdir()):
                    if image.suffix.lower() in IMAGE_SUFFIXES:
                        samples.append(Sample(image, label, name, split))
    if not samples:
        raise SystemExit(f"no images found under {data_root}")
    return samples


def build_encoder_adapter(model_id: str, modality: str):
    """Instantiate the SERVING adapter and load only its encoder.

    ``load()`` intentionally fails when no head exists, so the encoder is loaded
    directly — this is exactly the path the service takes minus the head.
    """
    registry = Registry.load()
    spec = registry.by_id.get(model_id)
    if spec is None:
        raise SystemExit(
            f"unknown model '{model_id}' — registry has {sorted(registry.by_id)}"
        )
    real_cls = REAL_ADAPTER_CLASSES.get(model_id)
    if real_cls is None:
        raise SystemExit(f"'{model_id}' has no real adapter (mock-only model)")
    if modality not in spec.modalities:
        raise SystemExit(
            f"'{model_id}' does not serve modality '{modality}' (has {spec.modalities})"
        )

    adapter = real_cls(spec, get_settings())
    import torch

    adapter._torch = torch  # noqa: SLF001 — deliberate reuse of the serving path
    encoder = adapter._load_encoder(modality)  # noqa: SLF001
    if encoder is None:
        raise SystemExit(
            f"{model_id}: encoder failed to load — check ml/weights/{spec.encoder_file} "
            f"(run scripts/download_weights.py) and that torch is installed"
        )
    encoder.eval()
    return adapter, encoder, spec


def extract_embeddings(adapter, encoder, spec, samples, modality, cache_path, batch_log=100):
    """Compute (N, embedding_dim) features, caching to .npz keyed by file path."""
    import numpy as np
    import torch
    from PIL import Image

    cached: dict[str, "np.ndarray"] = {}
    if cache_path.exists():
        with np.load(cache_path, allow_pickle=True) as blob:
            cached = {str(k): blob[k] for k in blob.files}
        print(f"  loaded {len(cached)} cached embeddings from {cache_path.name}")

    todo = [s for s in samples if str(s.path) not in cached]
    print(f"  {len(todo)} images to embed ({len(samples) - len(todo)} cached)")

    started = time.perf_counter()
    failures = 0
    for index, sample in enumerate(todo, start=1):
        try:
            with Image.open(sample.path) as image:
                image.load()
                tensor = adapter._preprocess(image, modality)  # noqa: SLF001
            with torch.inference_mode():
                features = adapter._embed(encoder, tensor)  # noqa: SLF001
            cached[str(sample.path)] = features.squeeze(0).float().numpy()
        except Exception as exc:  # noqa: BLE001 — one bad image must not kill a long run
            failures += 1
            print(f"    WARN {sample.path.name}: {type(exc).__name__}: {exc}")
        if index % batch_log == 0 or index == len(todo):
            rate = index / (time.perf_counter() - started)
            eta = (len(todo) - index) / rate if rate else 0
            print(
                f"    {index}/{len(todo)}  {rate:.1f} img/s  eta {eta / 60:.1f} min",
                flush=True,
            )
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(cache_path, **cached)

    if todo:
        np.savez(cache_path, **cached)
    if failures:
        print(f"  {failures} images failed to embed and were skipped")
    return cached


def assemble(samples, cached, labels):
    import numpy as np

    index_of = {label: i for i, label in enumerate(labels)}
    out: dict[str, tuple] = {}
    for split in ("train", "val"):
        rows = [s for s in samples if s.split == split and str(s.path) in cached]
        if not rows:
            out[split] = (np.zeros((0, 1), dtype=np.float32), np.zeros(0, dtype=np.int64), [])
            continue
        features = np.stack([cached[str(s.path)] for s in rows]).astype(np.float32)
        targets = np.array([index_of[s.label] for s in rows], dtype=np.int64)
        out[split] = (features, targets, rows)
    return out


def train_head(train_xy, val_xy, labels, *, epochs, lr, weight_decay, seed, log_every=10):
    """Class-weighted linear probe with early stopping on balanced val accuracy."""
    import numpy as np
    import torch

    torch.manual_seed(seed)
    x_train, y_train, _ = train_xy
    x_val, y_val, _ = val_xy

    # Standardize on train statistics; fold the transform into the linear layer at the
    # end so the serving adapter still sees a plain nn.Linear over raw embeddings.
    mean = x_train.mean(axis=0, keepdims=True)
    std = x_train.std(axis=0, keepdims=True) + 1e-6

    xt = torch.from_numpy((x_train - mean) / std)
    yt = torch.from_numpy(y_train)
    xv = torch.from_numpy((x_val - mean) / std) if len(x_val) else None
    yv = torch.from_numpy(y_val) if len(y_val) else None

    counts = np.bincount(y_train, minlength=len(labels)).astype(np.float32)
    weights = np.where(counts > 0, counts.sum() / (len(labels) * np.maximum(counts, 1)), 0.0)
    class_weight = torch.from_numpy(weights.astype(np.float32))

    model = torch.nn.Linear(x_train.shape[1], len(labels))
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    criterion = torch.nn.CrossEntropyLoss(weight=class_weight, label_smoothing=0.05)

    best = {"score": -1.0, "state": None, "epoch": -1}
    for epoch in range(1, epochs + 1):
        model.train()
        optimizer.zero_grad()
        loss = criterion(model(xt), yt)
        loss.backward()
        optimizer.step()
        scheduler.step()

        if xv is None:
            continue
        model.eval()
        with torch.inference_mode():
            predicted = model(xv).argmax(dim=1)
        score = balanced_accuracy(yv.numpy(), predicted.numpy(), len(labels))
        if score > best["score"]:
            best = {
                "score": score,
                "state": {k: v.clone() for k, v in model.state_dict().items()},
                "epoch": epoch,
            }
        if epoch % log_every == 0 or epoch == epochs:
            print(
                f"    epoch {epoch:3d}  loss {loss.item():.4f}  "
                f"val balanced-acc {score:.4f}  (best {best['score']:.4f} @ {best['epoch']})",
                flush=True,
            )

    if best["state"] is not None:
        model.load_state_dict(best["state"])

    # Fold standardization into the weights: y = W((x-m)/s)+b = (W/s)x + (b - W(m/s))
    with torch.inference_mode():
        scale = torch.from_numpy((1.0 / std).astype("float32"))
        shift = torch.from_numpy((mean / std).astype("float32"))
        folded_weight = model.weight * scale
        folded_bias = model.bias - (model.weight * shift).sum(dim=1)
        folded = torch.nn.Linear(x_train.shape[1], len(labels))
        folded.weight.copy_(folded_weight)
        folded.bias.copy_(folded_bias)

        if xv is not None:  # folding must be numerically identical
            raw_val = torch.from_numpy(x_val)
            delta = (folded(raw_val) - model(xv)).abs().max().item()
            if delta > 1e-2:
                raise RuntimeError(f"standardization folding drifted by {delta:.4f}")
    return folded, best


def balanced_accuracy(y_true, y_pred, n_classes) -> float:
    import numpy as np

    recalls = []
    for cls in range(n_classes):
        mask = y_true == cls
        if mask.sum():
            recalls.append(float((y_pred[mask] == cls).mean()))
    return float(np.mean(recalls)) if recalls else 0.0


def report(model, val_xy, labels) -> dict:
    """Per-class metrics plus the clinically meaningful referable split."""
    import numpy as np
    import torch

    from service.labels import REFERABLE_LABELS

    x_val, y_val, _ = val_xy
    if not len(x_val):
        return {"note": "no validation split"}
    with torch.inference_mode():
        logits = model(torch.from_numpy(x_val))
        probs = torch.softmax(logits, dim=1).numpy()
    predicted = probs.argmax(axis=1)

    per_class = {}
    for index, label in enumerate(labels):
        mask = y_val == index
        support = int(mask.sum())
        if not support:
            continue
        recall = float((predicted[mask] == index).mean())
        predicted_positive = int((predicted == index).sum())
        precision = (
            float((predicted[predicted == index] == y_val[predicted == index]).mean())
            if predicted_positive
            else 0.0
        )
        per_class[label] = {
            "support": support,
            "sensitivity": round(recall, 4),
            "precision": round(precision, 4),
        }

    referable = np.array([labels[i] in REFERABLE_LABELS for i in range(len(labels))])
    truth_referable = referable[y_val]
    pred_referable = referable[predicted]
    tp = int((truth_referable & pred_referable).sum())
    fn = int((truth_referable & ~pred_referable).sum())
    tn = int((~truth_referable & ~pred_referable).sum())
    fp = int((~truth_referable & pred_referable).sum())

    return {
        "accuracy": round(float((predicted == y_val).mean()), 4),
        "balanced_accuracy": round(balanced_accuracy(y_val, predicted, len(labels)), 4),
        "per_class": per_class,
        "referable": {
            "sensitivity": round(tp / (tp + fn), 4) if (tp + fn) else None,
            "specificity": round(tn / (tn + fp), 4) if (tn + fp) else None,
            "tp": tp, "fn": fn, "tn": tn, "fp": fp,
        },
        "n_val": int(len(y_val)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--model", required=True, help="council model_id (see registry.yaml)")
    parser.add_argument("--modality", default="fundus", choices=["fundus", "oct"])
    parser.add_argument("--datasets", nargs="*", help="limit to these dataset folders")
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument("--epochs", type=int, default=400)
    parser.add_argument("--lr", type=float, default=0.05)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--extract-only", action="store_true", help="cache embeddings, no training")
    parser.add_argument("--out", type=Path, default=None, help="override head output path")
    args = parser.parse_args()

    settings = get_settings()
    data_root = args.data_root or settings.data_dir / "datasets"

    print(f"[{args.model}] discovering data under {data_root}")
    samples = discover(data_root, args.datasets)
    by_split = Counter(s.split for s in samples)
    by_label = Counter(s.label for s in samples)
    by_dataset = Counter(s.dataset for s in samples)
    print(f"  {len(samples)} images  splits={dict(by_split)}")
    print(f"  datasets={dict(by_dataset)}")
    print(f"  labels={dict(by_label)}")

    labels = [label for label in CANONICAL_LABELS if by_label.get(label)]
    if len(labels) < 2:
        raise SystemExit(f"need ≥2 populated labels, found {labels}")
    print(f"  training over {len(labels)} labels: {labels}")

    print(f"[{args.model}] loading encoder")
    adapter, encoder, spec = build_encoder_adapter(args.model, args.modality)
    print(
        f"  {spec.arch} @{spec.input_size}px  feature_mode={spec.feature_mode}  "
        f"embedding={spec.embedding_dim}-d"
    )

    cache_dir = ML_ROOT / ".embeddings_cache"
    cache_path = cache_dir / f"{args.model}_{args.modality}_{spec.input_size}.npz"
    print(f"[{args.model}] extracting embeddings → {cache_path}")
    cached = extract_embeddings(adapter, encoder, spec, samples, args.modality, cache_path)
    if args.extract_only:
        print("extract-only: done")
        return 0

    data = assemble(samples, cached, labels)
    x_train, y_train, _ = data["train"]
    x_val, y_val, _ = data["val"]
    print(f"[{args.model}] train={len(y_train)}  val={len(y_val)}  dim={x_train.shape[1]}")
    if x_train.shape[1] != spec.embedding_dim:
        raise SystemExit(
            f"embedding dim {x_train.shape[1]} != registry {spec.embedding_dim}"
        )

    print(f"[{args.model}] training linear probe ({args.epochs} epochs)")
    model, best = train_head(
        data["train"], data["val"], labels,
        epochs=args.epochs, lr=args.lr, weight_decay=args.weight_decay, seed=args.seed,
    )
    metrics = report(model, data["val"], labels)
    print(json.dumps(metrics, indent=2))

    import torch

    out_path = args.out or settings.weights_dir / (spec.head_file or f"{args.model}_head.pt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "state_dict": model.state_dict(),
            "labels": labels,
            "metadata": {
                "model_id": args.model,
                "modality": args.modality,
                "arch": spec.arch,
                "input_size": spec.input_size,
                "feature_mode": spec.feature_mode,
                "embedding_dim": spec.embedding_dim,
                "trained_on": dict(by_dataset),
                "label_counts": dict(by_label),
                "n_train": int(len(y_train)),
                "n_val": int(len(y_val)),
                "epochs": args.epochs,
                "best_epoch": best["epoch"],
                "val_metrics": metrics,
                "method": "frozen-encoder linear probe (standardization folded into weights)",
                "status": "DEV ONLY — not clinically validated, encoder under a "
                          "non-commercial licence; see docs/RESEARCH.md and PLAN.md M5",
            },
        },
        out_path,
    )
    print(f"\nsaved head → {out_path}")
    print("restart the ML service to serve it (the adapter loads heads at startup)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
