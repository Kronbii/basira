"""Canonical condition labels (fundus v1) shared with the ML service contract."""
from __future__ import annotations

CANONICAL_LABELS: list[str] = [
    "normal",
    "dr_mild",
    "dr_moderate",
    "dr_severe",
    "dr_proliferative",
    "glaucoma_suspect",
    "amd",
    "media_opacity",
    "other",
]

REFERABLE_LABELS: set[str] = {
    "dr_moderate",
    "dr_severe",
    "dr_proliferative",
    "glaucoma_suspect",
    "amd",
}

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

_URGENT = {"dr_severe", "dr_proliferative"}
_SOON = {"dr_moderate", "glaucoma_suspect", "amd"}


def urgency_for(label: str) -> str:
    if label in _URGENT:
        return "urgent"
    if label in _SOON:
        return "soon"
    return "routine"


def display_name(label: str | None) -> str:
    if not label:
        return "—"
    return DISPLAY_NAMES.get(label, label)
