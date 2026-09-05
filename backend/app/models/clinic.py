from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow

if TYPE_CHECKING:
    from app.models.user import User


class Clinic(Base):
    __tablename__ = "clinics"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(400))
    phone: Mapped[str | None] = mapped_column(String(50))
    report_footer: Mapped[str | None] = mapped_column(Text)
    credits_balance: Mapped[int] = mapped_column(default=0)

    # --- report branding (M4) ---
    logo_path: Mapped[str | None] = mapped_column(String(500))  # relative to DATA_DIR
    license_number: Mapped[str | None] = mapped_column(String(100))
    doctor_signature_name: Mapped[str | None] = mapped_column(String(200))
    # Law 81/2018 art. 91 consent reference printed on every report; clinic-editable so
    # each controller can state its own consent wording.
    consent_text: Mapped[str | None] = mapped_column(Text)
    # Owner-facing ROI maths for the recall dashboard: USD per follow-up consult.
    consult_fee_usd: Mapped[int] = mapped_column(default=40)

    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    users: Mapped[list["User"]] = relationship(back_populates="clinic")
