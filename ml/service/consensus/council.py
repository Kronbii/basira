"""The council of doctors: fuse per-model opinions into one verdict.

Inputs are per-model canonical probability distributions that were already
temperature-calibrated by their adapters. The consensus distribution is
their mean; the verdict summarizes how the individual argmax "votes" line up;
the agreement score blends vote agreement with distributional similarity:

    agreement = 0.6 * (fraction of model pairs voting the same label)
              + 0.4 * (1 - mean pairwise Jensen-Shannon divergence, normalized)

Urgency / referability follow the shared API contract mapping.
"""

from __future__ import annotations

from typing import Literal, Mapping, Sequence

import numpy as np
from pydantic import BaseModel

from ..labels import CANONICAL_LABELS, DISPLAY_NAMES, is_referable, urgency_for
from ..preprocessing.quality import QualityResult

Verdict = Literal["unanimous", "majority", "split", "abstain"]
Urgency = Literal["routine", "soon", "urgent"]

_EPS = 1e-12
_LN2 = float(np.log(2.0))

VOTE_WEIGHT = 0.6
DIVERGENCE_WEIGHT = 0.4

RETAKE_GUIDANCE = (
    "Retake the image with steady fixation, a clean lens, proper focus and "
    "illumination, ensuring the full fundus field of view is captured."
)


class Consensus(BaseModel):
    probabilities: dict[str, float]
    top_label: str
    verdict: Verdict
    agreement_score: float
    urgency: Urgency
    referable: bool
    recommendation: str


def _as_vector(probabilities: Mapping[str, float]) -> np.ndarray:
    vector = np.array(
        [max(0.0, float(probabilities.get(label, 0.0))) for label in CANONICAL_LABELS]
    )
    total = vector.sum()
    if total <= 0:
        return np.full(len(CANONICAL_LABELS), 1.0 / len(CANONICAL_LABELS))
    return vector / total


def _js_divergence(p: np.ndarray, q: np.ndarray) -> float:
    """Jensen-Shannon divergence normalized to [0, 1] (1 = maximally different)."""
    m = 0.5 * (p + q)
    kl_pm = float(np.sum(p * np.log((p + _EPS) / (m + _EPS))))
    kl_qm = float(np.sum(q * np.log((q + _EPS) / (m + _EPS))))
    return float(np.clip((0.5 * kl_pm + 0.5 * kl_qm) / _LN2, 0.0, 1.0))


def _verdict_for_votes(votes: Sequence[str]) -> Verdict:
    counts: dict[str, int] = {}
    for vote in votes:
        counts[vote] = counts.get(vote, 0) + 1
    top_count = max(counts.values())
    if top_count == len(votes):
        return "unanimous"
    if top_count > len(votes) / 2:
        return "majority"
    return "split"


def _recommendation(top_label: str, urgency: Urgency, verdict: Verdict) -> str:
    if urgency == "urgent":
        text = (
            f"Findings consistent with {DISPLAY_NAMES[top_label]}. "
            "Refer to a retina specialist within 2 weeks."
        )
    elif urgency == "soon":
        text = (
            f"Findings consistent with {DISPLAY_NAMES[top_label]}. "
            "Ophthalmology follow-up within 1-3 months."
        )
    elif top_label == "normal":
        text = "No referable disease detected. Rescreen in 12 months."
    elif top_label == "dr_mild":
        text = (
            "Mild NPDR without referable features. Rescreen in 6-12 months "
            "and reinforce glycemic control."
        )
    elif top_label == "media_opacity":
        text = (
            "Media opacity limits grading. Consider repeat imaging or "
            "slit-lamp examination."
        )
    else:  # "other"
        text = (
            "Non-referable abnormality flagged. Correlate clinically at the "
            "next routine visit."
        )
    if verdict == "split":
        text += " Council models disagree - clinician review is advised."
    return text


def build_consensus(model_probabilities: Sequence[Mapping[str, float]]) -> Consensus:
    """Fuse one or more per-model probability distributions."""
    if not model_probabilities:
        raise ValueError("build_consensus requires at least one model result")

    vectors = np.stack([_as_vector(probs) for probs in model_probabilities])
    mean = vectors.mean(axis=0)
    mean = mean / mean.sum()

    top_index = int(np.argmax(mean))
    top_label = CANONICAL_LABELS[top_index]
    votes = [CANONICAL_LABELS[int(np.argmax(row))] for row in vectors]
    verdict = _verdict_for_votes(votes)

    n_models = len(vectors)
    if n_models >= 2:
        same_pairs = 0
        divergences: list[float] = []
        pair_count = 0
        for i in range(n_models):
            for j in range(i + 1, n_models):
                pair_count += 1
                if votes[i] == votes[j]:
                    same_pairs += 1
                divergences.append(_js_divergence(vectors[i], vectors[j]))
        vote_fraction = same_pairs / pair_count
        mean_divergence = float(np.mean(divergences))
    else:
        vote_fraction = 1.0
        mean_divergence = 0.0

    agreement = VOTE_WEIGHT * vote_fraction + DIVERGENCE_WEIGHT * (1.0 - mean_divergence)
    agreement = float(np.clip(agreement, 0.0, 1.0))

    urgency = urgency_for(top_label)
    return Consensus(
        probabilities={
            label: round(float(value), 6) for label, value in zip(CANONICAL_LABELS, mean)
        },
        top_label=top_label,
        verdict=verdict,
        agreement_score=round(agreement, 4),
        urgency=urgency,  # type: ignore[arg-type]
        referable=is_referable(top_label),
        recommendation=_recommendation(top_label, urgency, verdict),  # type: ignore[arg-type]
    )


def build_abstain_consensus(quality: QualityResult) -> Consensus:
    """Consensus returned when the quality gate rejects the image."""
    issues = "; ".join(quality.issues) if quality.issues else "insufficient image quality"
    recommendation = (
        f"Image quality insufficient for automated screening ({issues}). "
        f"{RETAKE_GUIDANCE}"
    )
    probabilities = {label: 0.0 for label in CANONICAL_LABELS}
    probabilities["media_opacity"] = 1.0
    return Consensus(
        probabilities=probabilities,
        top_label="media_opacity",
        verdict="abstain",
        agreement_score=0.0,
        urgency="routine",
        referable=False,
        recommendation=recommendation,
    )
