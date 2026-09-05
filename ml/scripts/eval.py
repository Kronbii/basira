#!/usr/bin/env python3
"""Evaluate council members and the consensus on a held-out split.

    python scripts/eval.py                                   # every member with a head
    python scripts/eval.py --models retfound_green hrvrl     # a subset
    python scripts/eval.py --split val --json out.json

Answers three questions:

1. How good is each council member on its own?
2. Is the council better than its members? (If not, the ensemble is decoration.)
3. **Does agreement predict correctness?** This is the product's central claim — that a
   unanimous verdict is more trustworthy than a split one, and that splits are worth
   routing to a human. If accuracy is flat across verdict types, the agreement score is
   not carrying information and the UI should stop implying that it does.

Members without a trained head are EXCLUDED, not mocked: scoring the deterministic mock
would fabricate a result. Requires the torch venv (ml/.venv-models/bin/python) and the
embedding cache written by scripts/finetune.py (re-extracted here if missing).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML_ROOT))

from scripts.finetune import (  # noqa: E402
    build_encoder_adapter,
    discover,
    extract_embeddings,
)
from service.config import get_settings  # noqa: E402
from service.consensus.council import build_consensus  # noqa: E402
from service.labels import CANONICAL_LABELS, REFERABLE_LABELS  # noqa: E402
from service.registry import REAL_ADAPTER_CLASSES, Registry  # noqa: E402


def load_member(model_id: str, modality: str, samples, settings):
    """Return (labels, {path: probability-vector}) for one member, or None."""
    import numpy as np
    import torch

    registry = Registry.load()
    spec = registry.by_id[model_id]
    head_path = settings.weights_dir / (spec.head_file or f"{model_id}_head.pt")
    if not head_path.exists():
        print(f"  {model_id}: SKIPPED — no trained head at {head_path.name}")
        return None

    adapter, encoder, spec = build_encoder_adapter(model_id, modality)
    cache_path = ML_ROOT / ".embeddings_cache" / f"{model_id}_{modality}_{spec.input_size}.npz"
    cached = extract_embeddings(adapter, encoder, spec, samples, modality, cache_path)

    checkpoint = torch.load(head_path, map_location="cpu", weights_only=False)
    labels = list(checkpoint["labels"])
    state = checkpoint.get("state_dict", checkpoint)
    weight = state["weight"]
    head = torch.nn.Linear(weight.shape[1], weight.shape[0])
    head.load_state_dict({"weight": weight, "bias": state["bias"]})
    head.eval()

    temperature = float(spec.temperature or 1.0)
    out: dict[str, "np.ndarray"] = {}
    with torch.inference_mode():
        for sample in samples:
            features = cached.get(str(sample.path))
            if features is None:
                continue
            logits = head(torch.from_numpy(features).unsqueeze(0))
            out[str(sample.path)] = torch.softmax(logits / temperature, dim=-1)[0].numpy()
    print(f"  {model_id}: {len(out)} predictions, {len(labels)} classes, T={temperature}")
    return labels, out


def classification_metrics(truth, predicted, labels) -> dict:
    import numpy as np

    truth_a, pred_a = np.array(truth), np.array(predicted)
    recalls, per_class = [], {}
    for label in labels:
        mask = truth_a == label
        if not mask.sum():
            continue
        recall = float((pred_a[mask] == label).mean())
        recalls.append(recall)
        chosen = pred_a == label
        per_class[label] = {
            "support": int(mask.sum()),
            "sensitivity": round(recall, 4),
            "precision": round(float((truth_a[chosen] == label).mean()), 4) if chosen.sum() else 0.0,
        }

    ref_truth = np.array([t in REFERABLE_LABELS for t in truth])
    ref_pred = np.array([p in REFERABLE_LABELS for p in predicted])
    tp = int((ref_truth & ref_pred).sum())
    fn = int((ref_truth & ~ref_pred).sum())
    tn = int((~ref_truth & ~ref_pred).sum())
    fp = int((~ref_truth & ref_pred).sum())
    return {
        "n": len(truth),
        "accuracy": round(float((truth_a == pred_a).mean()), 4),
        "balanced_accuracy": round(float(np.mean(recalls)) if recalls else 0.0, 4),
        "per_class": per_class,
        "referable": {
            "sensitivity": round(tp / (tp + fn), 4) if (tp + fn) else None,
            "specificity": round(tn / (tn + fp), 4) if (tn + fp) else None,
            "tp": tp, "fn": fn, "tn": tn, "fp": fp,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").strip().split("\n")[0])
    parser.add_argument("--models", nargs="*", help="model_ids (default: all with heads)")
    parser.add_argument("--modality", default="fundus", choices=["fundus", "oct"])
    parser.add_argument("--split", default="val", choices=["val", "train"])
    parser.add_argument("--datasets", nargs="*")
    parser.add_argument("--data-root", type=Path, default=None)
    parser.add_argument("--json", type=Path, help="write the full report here")
    args = parser.parse_args()

    settings = get_settings()
    data_root = args.data_root or settings.data_dir / "datasets"
    samples = [s for s in discover(data_root, args.datasets) if s.split == args.split]
    if not samples:
        raise SystemExit(f"no samples in split '{args.split}' under {data_root}")
    print(f"evaluating on {len(samples)} '{args.split}' images")
    print(f"  label distribution: {dict(Counter(s.label for s in samples))}\n")

    registry = Registry.load()
    candidates = args.models or [
        spec.model_id
        for spec in registry.specs
        if spec.model_id in REAL_ADAPTER_CLASSES and args.modality in spec.modalities
    ]

    print("loading members:")
    members: dict[str, tuple] = {}
    for model_id in candidates:
        loaded = load_member(model_id, args.modality, samples, settings)
        if loaded:
            members[model_id] = loaded
    if not members:
        raise SystemExit(
            "no council member has a trained head — run scripts/finetune.py first "
            "(a mock member would fabricate results, so evaluating it is meaningless)"
        )

    truth_by_path = {str(s.path): s.label for s in samples}
    paths = [p for p in truth_by_path if all(p in probs for _, probs in members.values())]
    print(f"\n{len(paths)} images have predictions from all {len(members)} member(s)")

    report: dict = {
        "split": args.split,
        "n_images": len(paths),
        "members_evaluated": sorted(members),
        "members_skipped": sorted(set(candidates) - set(members)),
        "per_model": {},
    }

    truth = [truth_by_path[p] for p in paths]
    for model_id, (labels, probs) in members.items():
        predicted = [labels[int(probs[p].argmax())] for p in paths]
        report["per_model"][model_id] = classification_metrics(truth, predicted, CANONICAL_LABELS)

    # --- council: run the REAL consensus code over the members' probabilities ---
    council_pred, verdicts, agreements = [], [], []
    for path in paths:
        distributions = []
        for model_id, (labels, probs) in members.items():
            spec = registry.by_id[model_id]
            canonical = {label: 0.0 for label in CANONICAL_LABELS}
            for label, value in zip(labels, probs[path]):
                canonical[spec.label_map.get(label, label)] += float(value)
            distributions.append(canonical)
        consensus = build_consensus(distributions)
        council_pred.append(consensus.top_label)
        verdicts.append(consensus.verdict)
        agreements.append(float(consensus.agreement_score))

    report["council"] = classification_metrics(truth, council_pred, CANONICAL_LABELS)

    # --- the product claim: does agreement track correctness? ---
    correct = [t == p for t, p in zip(truth, council_pred)]
    by_verdict: dict[str, list[bool]] = defaultdict(list)
    for verdict, is_correct in zip(verdicts, correct):
        by_verdict[verdict].append(is_correct)
    report["agreement_analysis"] = {
        "by_verdict": {
            verdict: {
                "n": len(flags),
                "share": round(len(flags) / len(correct), 4),
                "accuracy": round(sum(flags) / len(flags), 4),
            }
            for verdict, flags in sorted(by_verdict.items())
        },
        "mean_agreement_when_correct": round(
            sum(a for a, c in zip(agreements, correct) if c) / max(sum(correct), 1), 4
        ),
        "mean_agreement_when_wrong": round(
            sum(a for a, c in zip(agreements, correct) if not c) / max(len(correct) - sum(correct), 1), 4
        ),
    }

    print("\n" + "=" * 68)
    for model_id, metrics in report["per_model"].items():
        ref = metrics["referable"]
        print(
            f"{model_id:18s} acc={metrics['accuracy']:.3f} balanced={metrics['balanced_accuracy']:.3f} "
            f"referable sens={ref['sensitivity']} spec={ref['specificity']}"
        )
    council, ref = report["council"], report["council"]["referable"]
    print(
        f"{'COUNCIL':18s} acc={council['accuracy']:.3f} balanced={council['balanced_accuracy']:.3f} "
        f"referable sens={ref['sensitivity']} spec={ref['specificity']}"
    )
    print("\nagreement vs correctness (the core product claim):")
    for verdict, stats in report["agreement_analysis"]["by_verdict"].items():
        print(f"  {verdict:10s} n={stats['n']:5d} ({stats['share']:6.1%})  accuracy={stats['accuracy']:.3f}")
    analysis = report["agreement_analysis"]
    print(
        f"  mean agreement — correct: {analysis['mean_agreement_when_correct']:.3f}  "
        f"wrong: {analysis['mean_agreement_when_wrong']:.3f}"
    )
    if len(members) < 2:
        print("  (only one member has a head — council numbers mirror it; train the others)")

    if args.json:
        args.json.write_text(json.dumps(report, indent=2))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
