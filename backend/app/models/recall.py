from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow

if TYPE_CHECKING:
    from app.models.patient import Patient

RECALL_STATUSES = ("pending", "contacted", "booked", "completed", "cancelled")
RECALL_CHANNELS = ("whatsapp", "sms", "phone")


class RecallTask(Base):
    """One scheduled follow-up, created when a doctor signs off an analysis.

    The interval comes from `app.services.recall.plan_for` (a clinical-workflow
    convention, not a medical guideline). One task per analysis: re-reviewing an analysis
    updates the existing task rather than piling up duplicates.
    """

    __tablename__ = "recall_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id"), unique=True, index=True
    )
    due_date: Mapped[date] = mapped_column(Date, index=True)
    reason_label: Mapped[str] = mapped_column(String(40))
    interval_label: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    channel: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    contacted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    patient: Mapped["Patient"] = relationship()
