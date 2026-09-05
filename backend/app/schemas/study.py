from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class StudyCreate(BaseModel):
    patient_id: int
    modality: Literal["fundus", "oct"]
    eye: Literal["OD", "OS", "OU"]
    notes: str | None = Field(default=None, max_length=5000)
