from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PatientCreate(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    dob: date
    sex: str = Field(min_length=1, max_length=10)
    phone: str | None = Field(default=None, max_length=50)
    national_id: str | None = Field(default=None, max_length=60)
    medical_notes: str | None = Field(default=None, max_length=5000)
    diabetic: bool = False


class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    dob: date | None = None
    sex: str | None = Field(default=None, min_length=1, max_length=10)
    phone: str | None = Field(default=None, max_length=50)
    national_id: str | None = Field(default=None, max_length=60)
    medical_notes: str | None = Field(default=None, max_length=5000)
    diabetic: bool | None = None


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    first_name: str
    last_name: str
    dob: date
    sex: str
    phone: str | None
    national_id: str | None
    medical_notes: str | None
    diabetic: bool
    created_at: datetime
