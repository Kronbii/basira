"""Audit trail writer. Adds to the session; the caller owns the commit."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.audit import AuditLog


def log(
    db: Session,
    *,
    clinic_id: int,
    actor_id: int | None,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            clinic_id=clinic_id,
            actor_id=actor_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            meta=meta or {},
        )
    )
