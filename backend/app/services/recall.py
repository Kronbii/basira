"""Follow-up (recall) interval mapping — the single source of truth.

**This is a clinical-workflow convention, not a medical guideline.** The intervals below
are the recall cadence Basira schedules so that no screened patient is lost to follow-up;
they are deliberately conservative defaults for a *screening* service and they are not a
reproduction of, nor a claim of equivalence to, ICO/AAO/NICE guidance. The reviewing
physician owns the final follow-up decision and may change the due date on the recall
task at any time. Every report kind prints this caveat in its footer.

The mapping is deterministic — the same (label, verdict, diabetic) triple always produces
the same plan, so a report and its recall task can never disagree.

| Situation                              | Interval  | Action              |
|----------------------------------------|-----------|---------------------|
| `dr_proliferative`, `dr_severe`        | 2 weeks   | urgent referral     |
| `dr_moderate`                          | 3 months  | ophthalmology review|
| `dr_mild`                              | 6 months  | rescreen            |
| `glaucoma_suspect`, `amd`, `other`     | 1 month   | specialist opinion  |
| `normal` — diabetic patient            | 12 months | annual rescreen     |
| `normal` — non-diabetic patient        | 24 months | rescreen            |
| `media_opacity` or an `abstain` verdict| 2 weeks   | retake the image    |
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# Interval keys double as i18n keys in report_strings.STRINGS ("interval_<key>").
INTERVAL_DAYS: dict[str, int] = {
    "2_weeks": 14,
    "1_month": 30,
    "3_months": 90,
    "6_months": 180,
    "12_months": 365,
    "24_months": 730,
}

# Action keys double as i18n keys in report_strings.STRINGS ("recall_action_<key>").
ACTION_URGENT_REFERRAL = "urgent_referral"
ACTION_OPHTHALMOLOGY = "ophthalmology_review"
ACTION_SPECIALIST = "specialist_opinion"
ACTION_RESCREEN = "rescreen"
ACTION_RETAKE = "retake"

_RETAKE_LABELS = frozenset({"media_opacity"})
_URGENT_LABELS = frozenset({"dr_proliferative", "dr_severe"})
_SPECIALIST_LABELS = frozenset({"glaucoma_suspect", "amd", "other"})


@dataclass(frozen=True)
class RecallPlan:
    """A deterministic follow-up plan for one reviewed analysis."""

    interval_label: str  # key into INTERVAL_DAYS, e.g. "3_months"
    days: int
    action: str  # one of the ACTION_* keys
    reason_label: str  # the canonical finding that drove the interval

    def due_date(self, from_date: date | None = None) -> date:
        return (from_date or date.today()) + timedelta(days=self.days)


def _plan(interval_label: str, action: str, reason_label: str) -> RecallPlan:
    return RecallPlan(
        interval_label=interval_label,
        days=INTERVAL_DAYS[interval_label],
        action=action,
        reason_label=reason_label,
    )


def plan_for(
    label: str | None, *, verdict: str | None = None, diabetic: bool = False
) -> RecallPlan:
    """Follow-up plan for a final (doctor-reviewed) label.

    `verdict` is the council verdict: an `abstain` (quality gate failed, no diagnosis)
    always schedules a 2-week retake regardless of label.
    """
    reason = label or "abstain"
    if verdict == "abstain" or label is None or label in _RETAKE_LABELS:
        return _plan("2_weeks", ACTION_RETAKE, reason)
    if label in _URGENT_LABELS:
        return _plan("2_weeks", ACTION_URGENT_REFERRAL, reason)
    if label == "dr_moderate":
        return _plan("3_months", ACTION_OPHTHALMOLOGY, reason)
    if label == "dr_mild":
        return _plan("6_months", ACTION_RESCREEN, reason)
    if label in _SPECIALIST_LABELS:
        return _plan("1_month", ACTION_SPECIALIST, reason)
    if label == "normal":
        interval = "12_months" if diabetic else "24_months"
        return _plan(interval, ACTION_RESCREEN, reason)
    # Unknown label: treat like a specialist opinion rather than silently dropping it.
    return _plan("1_month", ACTION_SPECIALIST, reason)
