from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow

if TYPE_CHECKING:
    from app.models.study import Study
    from app.models.user import User


class AnalysisJob(Base):
    __tablename__ = "analysis_jobs"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    study_id: Mapped[int] = mapped_column(ForeignKey("studies.id"), index=True)
    status: Mapped[str] = mapped_column(
        String(20), default="queued", index=True
    )  # queued | running | done | failed
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    quality_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    consensus_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    stub_mode: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column()
    completed_at: Mapped[datetime | None] = mapped_column()

    study: Mapped["Study"] = relationship(back_populates="analyses")
    review: Mapped["DoctorReview | None"] = relationship(
        back_populates="analysis", uselist=False
    )


class DoctorReview(Base):
    __tablename__ = "doctor_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("analysis_jobs.id"), unique=True, index=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="pending"
    )  # pending | confirmed | overridden
    label: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column()

    analysis: Mapped["AnalysisJob"] = relationship(back_populates="review")
    reviewer: Mapped["User | None"] = relationship()
