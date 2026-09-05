from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ClinicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    address: str | None
    phone: str | None
    report_footer: str | None
    credits_balance: int
    created_at: datetime
    # --- M4 branding / compliance ---
    # `/api/v1/assets/...` path; the frontend appends `?token=` (an <img> cannot send
    # an Authorization header). None when the clinic has not uploaded a logo.
    logo_url: str | None = None
    license_number: str | None = None
    doctor_signature_name: str | None = None
    consent_text: str | None = None
    consult_fee_usd: int = 40


class ClinicUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=400)
    phone: str | None = Field(default=None, max_length=50)
    report_footer: str | None = Field(default=None, max_length=2000)
    license_number: str | None = Field(default=None, max_length=100)
    doctor_signature_name: str | None = Field(default=None, max_length=200)
    consent_text: str | None = Field(default=None, max_length=2000)
    consult_fee_usd: int | None = Field(default=None, ge=0, le=100000)
