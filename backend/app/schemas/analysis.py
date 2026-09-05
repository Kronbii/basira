from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ReviewRequest(BaseModel):
    action: Literal["confirm", "override"]
    label: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=5000)


class ReportRequest(BaseModel):
    """`kind` chooses the audience: the clinical record or the patient's one-pager."""

    lang: Literal["en", "fr", "ar"] = "en"
    kind: Literal["clinical", "patient"] = "clinical"


class ShareRequest(BaseModel):
    """Link lifetime in days; clamped to `SHARE_LINK_MAX_DAYS` server-side."""

    expires_in_days: int | None = Field(default=None, ge=1, le=365)
