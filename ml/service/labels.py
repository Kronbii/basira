"""Canonical condition labels (fundus v1) and label-space helpers.

This module is dependency-light on purpose: adapters, consensus and the API
layer all import from here without circular imports.
"""

from __future__ import annotations

from typing import Mapping

CANONICAL_LABELS: tuple[str, ...] = (
    "normal",
    "dr_mild",
    "dr_moderate",
    "dr_severe",
    "dr_proliferative",
    "glaucoma_suspect",
    "amd",
    "media_opacity",
    "other",
)

DISPLAY_NAMES: dict[str, str] = {
    "normal": "No referable disease",
    "dr_mild": "Mild NPDR",
    "dr_moderate": "Moderate NPDR",
    "dr_severe": "Severe NPDR",
    "dr_proliferative": "Proliferative DR",
    "glaucoma_suspect": "Glaucoma suspect",
    "amd": "Age-related macular degeneration",
    "media_opacity": "Media opacity / ungradeable region",
    "other": "Other abnormality",
}

REFERABLE_LABELS: frozenset[str] = frozenset(
    {"dr_moderate", "dr_severe", "dr_proliferative", "glaucoma_suspect", "amd"}
)

URGENT_LABELS: frozenset[str] = frozenset({"dr_severe", "dr_proliferative"})
SOON_LABELS: frozenset[str] = frozenset({"dr_moderate", "glaucoma_suspect", "amd"})


def urgency_for(label: str) -> str:
    if label in URGENT_LABELS:
        return "urgent"
    if label in SOON_LABELS:
        return "soon"
    return "routine"


def is_referable(label: str) -> bool:
    return label in REFERABLE_LABELS


def map_to_canonical(
    native_probs: Mapping[str, float], label_map: Mapping[str, str]
) -> dict[str, float]:
    """Aggregate a native-label probability vector into the canonical space.

    Native labels missing from ``label_map`` pass through when they are already
    canonical (heads fine-tuned by scripts/finetune.py emit canonical labels);
    anything else is folded into "other". The result is renormalized to sum
    to 1 whenever any mass survived the mapping.
    """
    canonical = {label: 0.0 for label in CANONICAL_LABELS}
    for native, prob in native_probs.items():
        target = label_map.get(native)
        if target is None:
            target = native if native in canonical else "other"
        elif target not in canonical:
            target = "other"
        canonical[target] += float(prob)
    total = sum(canonical.values())
    if total > 0:
        canonical = {label: value / total for label, value in canonical.items()}
    return canonical
