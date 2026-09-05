from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow

if TYPE_CHECKING:
    from app.models.analysis import AnalysisJob


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    analysis_id: Mapped[str] = mapped_column(ForeignKey("analysis_jobs.id"), index=True)
    clinic_id: Mapped[int] = mapped_column(ForeignKey("clinics.id"), index=True)
    lang: Mapped[str] = mapped_column(String(5), default="en")  # en | fr | ar
    kind: Mapped[str] = mapped_column(String(20), default="clinical")  # clinical | patient
    path: Mapped[str] = mapped_column(String(500))  # relative to DATA_DIR
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    analysis: Mapped["AnalysisJob"] = relationship()
