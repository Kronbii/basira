from __future__ import annotations

from pydantic import BaseModel, Field


class RecallUpdate(BaseModel):
    """Worklist update. `status` accepts the display aliases (`due`, `done`) too —
    see `app.services.recall_tasks.STATUS_ALIASES`."""

    status: str | None = Field(default=None, max_length=20)
    channel: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)
