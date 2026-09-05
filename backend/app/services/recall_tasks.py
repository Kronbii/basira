"""Recall worklist: turning a signed-off analysis into a follow-up the clinic can work.

The *interval* is decided by `app.services.recall` (a clinical-workflow convention, not a
medical guideline). This module owns the database side: creating one task per analysis
when the doctor signs off, serving the worklist, and the owner-facing ROI numbers.

Status vocabulary (`pending → contacted → booked → completed`, or `cancelled`):

| status      | meaning                                                          |
|-------------|------------------------------------------------------------------|
| `pending`   | scheduled, nobody has contacted the patient yet                   |
| `contacted` | the clinic reached the patient (WhatsApp/SMS/phone)               |
| `booked`    | the patient has an appointment                                    |
| `completed` | the follow-up visit happened                                      |
| `cancelled` | the clinic dropped the recall (patient declined, moved away, …)   |

`due`/`open`/`scheduled`/`done` are accepted as input aliases so a client using the
worklist's display vocabulary is not rejected.

**Revenue estimate.** `estimated_revenue_usd = (recalls contacted or booked this month)
× clinic.consult_fee_usd`. `contacted_at` is stamped on the first engagement, whether the
clinic marks the row contacted or jumps straight to booked, so no patient is counted
twice. It is a *pipeline estimate* of what the recall list is worth, not billed revenue.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.labels import urgency_for
from app.models.analysis import AnalysisJob, DoctorReview
from app.models.clinic import Clinic
from app.models.patient import Patient
from app.models.recall import RECALL_CHANNELS, RECALL_STATUSES, RecallTask
from app.services import audit, recall as recall_rules

STATUS_ALIASES: dict[str, str] = {
    "due": "pending",
    "open": "pending",
    "scheduled": "pending",
    "done": "completed",
}

# Months are what the worklist UI shows; two weeks is the only sub-month interval.
INTERVAL_MONTHS: dict[str, float] = {
    "2_weeks": 0.5,
    "1_month": 1,
    "3_months": 3,
    "6_months": 6,
    "12_months": 12,
    "24_months": 24,
}

_ENGAGED = ("contacted", "booked", "completed")
_BOOKED = ("booked", "completed")


def normalize_status(value: str | None) -> str | None:
    """Map an input status (or alias) onto the stored vocabulary. None when unknown."""
    if not value:
        return None
    lowered = value.strip().lower()
    lowered = STATUS_ALIASES.get(lowered, lowered)
    return lowered if lowered in RECALL_STATUSES else None


def normalize_channel(value: str | None) -> str | None:
    if not value:
        return None
    lowered = value.strip().lower()
    return lowered if lowered in RECALL_CHANNELS else None


def plan_for_job(job: AnalysisJob, review: DoctorReview | None = None) -> recall_rules.RecallPlan:
    """The follow-up plan implied by an analysis and its (optional) doctor review."""
    consensus: dict[str, Any] = job.consensus_json or {}
    review = review if review is not None else job.review
    label = (
        review.label
        if review is not None and review.status != "pending"
        else consensus.get("top_label")
    )
    diabetic = bool(job.study.patient.diabetic) if job.study and job.study.patient else False
    return recall_rules.plan_for(
        label, verdict=consensus.get("verdict"), diabetic=diabetic
    )


def upsert_for_review(
    db: Session, job: AnalysisJob, review: DoctorReview, actor_id: int | None
) -> RecallTask:
    """Create (or refresh) the follow-up task for a signed-off analysis.

    One task per analysis. Re-reviewing an analysis re-derives the interval and due date
    from the new label but keeps whatever work the clinic has already done on the row
    (status, channel, notes, first-contact timestamp) — a corrected label must never
    silently un-book a patient.
    """
    plan = plan_for_job(job, review)
    task = db.scalar(select(RecallTask).where(RecallTask.analysis_id == job.id))
    created = task is None
    if task is None:
        task = RecallTask(
            clinic_id=job.clinic_id,
            patient_id=job.study.patient_id,
            analysis_id=job.id,
            status="pending",
        )
        db.add(task)
    task.due_date = plan.due_date()
    task.reason_label = plan.reason_label
    task.interval_label = plan.interval_label
    db.flush()

    audit.log(
        db,
        clinic_id=job.clinic_id,
        actor_id=actor_id,
        action="recall.created" if created else "recall.rescheduled",
        entity_type="recall",
        entity_id=task.id,
        meta={
            "analysis_id": job.id,
            "interval": plan.interval_label,
            "due_date": task.due_date.isoformat(),
            "reason": plan.reason_label,
        },
    )
    return task


def serialize(task: RecallTask, patient: Patient | None = None) -> dict[str, Any]:
    patient = patient or task.patient
    today = date.today()
    overdue = task.status == "pending" and task.due_date < today
    return {
        "id": task.id,
        "clinic_id": task.clinic_id,
        "patient_id": task.patient_id,
        "patient_name": (
            f"{patient.first_name} {patient.last_name}" if patient else None
        ),
        "patient_phone": patient.phone if patient else None,
        "analysis_id": task.analysis_id,
        "finding": task.reason_label,
        "urgency": urgency_for(task.reason_label),
        "due_date": task.due_date.isoformat(),
        "interval": task.interval_label,
        "interval_months": INTERVAL_MONTHS.get(task.interval_label),
        "status": task.status,
        "overdue": overdue,
        "channel": task.channel,
        "notes": task.notes,
        "contacted_at": task.contacted_at.isoformat() if task.contacted_at else None,
        "last_contacted_at": task.contacted_at.isoformat() if task.contacted_at else None,
        "created_at": task.created_at.isoformat(),
    }


def list_tasks(
    db: Session,
    clinic_id: int,
    *,
    status: str | None = None,
    due_before: date | None = None,
    overdue: bool = False,
    limit: int = 200,
) -> list[RecallTask]:
    stmt = select(RecallTask).where(RecallTask.clinic_id == clinic_id)
    normalized = normalize_status(status)
    if status and normalized is None:
        return []
    if normalized:
        stmt = stmt.where(RecallTask.status == normalized)
    if due_before is not None:
        stmt = stmt.where(RecallTask.due_date <= due_before)
    if overdue:
        stmt = stmt.where(
            RecallTask.due_date < date.today(), RecallTask.status == "pending"
        )
    stmt = stmt.order_by(RecallTask.due_date.asc(), RecallTask.id.asc()).limit(limit)
    return list(db.scalars(stmt).all())


def apply_update(
    task: RecallTask,
    *,
    status: str | None,
    channel: str | None,
    notes: str | None,
    now: datetime | None = None,
) -> None:
    """Apply a worklist update, stamping the first-engagement timestamp."""
    if channel is not None:
        task.channel = channel
    if notes is not None:
        task.notes = notes
    if status is not None:
        task.status = status
        if status in _ENGAGED and task.contacted_at is None:
            task.contacted_at = now or utcnow()


def _month_start(today: date) -> datetime:
    return datetime(today.year, today.month, 1)


def stats(db: Session, clinic: Clinic) -> dict[str, Any]:
    """The owner-facing recall dashboard numbers (see the module docstring)."""
    today = date.today()
    week_end = today + timedelta(days=7)
    month_start = _month_start(today)
    tasks = list(
        db.scalars(select(RecallTask).where(RecallTask.clinic_id == clinic.id)).all()
    )

    due_this_week = sum(
        1 for t in tasks if t.status == "pending" and today <= t.due_date <= week_end
    )
    overdue = sum(1 for t in tasks if t.status == "pending" and t.due_date < today)
    engaged = [
        t
        for t in tasks
        if t.status in _ENGAGED and t.contacted_at is not None and t.contacted_at >= month_start
    ]
    contacted_this_month = len(engaged)
    booked_this_month = sum(1 for t in engaged if t.status in _BOOKED)
    fee = clinic.consult_fee_usd or 0
    return {
        "due_this_week": due_this_week,
        "overdue": overdue,
        "contacted_this_month": contacted_this_month,
        "booked_this_month": booked_this_month,
        "estimated_revenue_usd": contacted_this_month * fee,
        "consult_fee_usd": fee,
    }
