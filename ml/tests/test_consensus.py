"""Unit tests for the council consensus engine."""

from __future__ import annotations

import pytest

from service.consensus.council import build_abstain_consensus, build_consensus
from service.labels import CANONICAL_LABELS, REFERABLE_LABELS, urgency_for
from service.preprocessing.quality import QualityResult


def dist(label: str, weight: float = 0.7) -> dict[str, float]:
    """A distribution with ``weight`` on ``label`` and the rest uniform."""
    remainder = (1.0 - weight) / (len(CANONICAL_LABELS) - 1)
    return {l: weight if l == label else remainder for l in CANONICAL_LABELS}


def one_hot(label: str) -> dict[str, float]:
    return {l: 1.0 if l == label else 0.0 for l in CANONICAL_LABELS}


class TestVerdicts:
    def test_unanimous(self) -> None:
        consensus = build_consensus([dist("amd"), dist("amd"), dist("amd")])
        assert consensus.verdict == "unanimous"
        assert consensus.top_label == "amd"
        assert consensus.agreement_score > 0.8

    def test_majority(self) -> None:
        consensus = build_consensus([dist("amd"), dist("amd"), dist("normal")])
        assert consensus.verdict == "majority"
        assert consensus.top_label == "amd"

    def test_split(self) -> None:
        consensus = build_consensus(
            [dist("amd", 0.6), dist("normal", 0.6), dist("dr_severe", 0.6)]
        )
        assert consensus.verdict == "split"
        assert "review" in consensus.recommendation.lower()

    def test_two_models_disagreeing_is_split(self) -> None:
        consensus = build_consensus([dist("amd"), dist("normal")])
        assert consensus.verdict == "split"

    def test_single_model_is_unanimous(self) -> None:
        consensus = build_consensus([dist("dr_mild")])
        assert consensus.verdict == "unanimous"
        assert consensus.agreement_score == 1.0

    def test_empty_input_rejected(self) -> None:
        with pytest.raises(ValueError):
            build_consensus([])


class TestAgreementScore:
    def test_identical_distributions_score_one(self) -> None:
        consensus = build_consensus([dist("normal")] * 3)
        assert consensus.agreement_score == pytest.approx(1.0, abs=1e-6)

    def test_maximally_different_score_near_zero(self) -> None:
        consensus = build_consensus(
            [one_hot("normal"), one_hot("amd"), one_hot("dr_severe")]
        )
        assert consensus.agreement_score < 0.1

    def test_bounds_on_many_combinations(self) -> None:
        cases = [
            [one_hot("normal"), one_hot("amd")],
            [dist("amd", 0.5), dist("amd", 0.9)],
            [dist("normal"), one_hot("dr_proliferative"), dist("other", 0.46)],
            [dist(label) for label in CANONICAL_LABELS],
        ]
        for case in cases:
            score = build_consensus(case).agreement_score
            assert 0.0 <= score <= 1.0

    def test_disagreement_lowers_score(self) -> None:
        agree = build_consensus([dist("amd")] * 3).agreement_score
        disagree = build_consensus(
            [dist("amd"), dist("normal"), dist("dr_severe")]
        ).agreement_score
        assert disagree < agree


class TestUrgencyMapping:
    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("normal", "routine"),
            ("dr_mild", "routine"),
            ("dr_moderate", "soon"),
            ("dr_severe", "urgent"),
            ("dr_proliferative", "urgent"),
            ("glaucoma_suspect", "soon"),
            ("amd", "soon"),
            ("media_opacity", "routine"),
            ("other", "routine"),
        ],
    )
    def test_contract_mapping(self, label: str, expected: str) -> None:
        assert urgency_for(label) == expected
        consensus = build_consensus([dist(label)] * 3)
        assert consensus.top_label == label
        assert consensus.urgency == expected
        assert consensus.referable == (label in REFERABLE_LABELS)


class TestRecommendations:
    def test_urgent_mentions_two_weeks(self) -> None:
        consensus = build_consensus([dist("dr_proliferative")] * 3)
        assert "2 weeks" in consensus.recommendation

    def test_soon_mentions_follow_up(self) -> None:
        consensus = build_consensus([dist("glaucoma_suspect")] * 3)
        assert "1-3 months" in consensus.recommendation

    def test_routine_normal_mentions_rescreen(self) -> None:
        consensus = build_consensus([dist("normal")] * 3)
        assert "12 months" in consensus.recommendation


class TestAbstain:
    def test_abstain_shape_and_guidance(self) -> None:
        quality = QualityResult(gradeable=False, score=0.1, issues=["image too dark (underexposed)"])
        consensus = build_abstain_consensus(quality)
        assert consensus.verdict == "abstain"
        assert consensus.referable is False
        assert consensus.urgency == "routine"
        assert consensus.agreement_score == 0.0
        assert "retake" in consensus.recommendation.lower()
        assert "too dark" in consensus.recommendation
        assert set(consensus.probabilities) == set(CANONICAL_LABELS)


class TestProbabilities:
    def test_mean_probabilities_sum_to_one(self) -> None:
        consensus = build_consensus([dist("amd"), dist("normal", 0.5)])
        assert sum(consensus.probabilities.values()) == pytest.approx(1.0, abs=1e-4)
        assert set(consensus.probabilities) == set(CANONICAL_LABELS)

    def test_top_label_matches_argmax(self) -> None:
        consensus = build_consensus([dist("dr_moderate"), dist("dr_moderate", 0.5)])
        best = max(consensus.probabilities, key=consensus.probabilities.__getitem__)
        assert consensus.top_label == best
