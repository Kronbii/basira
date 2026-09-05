from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.models.billing import CreditLedgerEntry
from app.models.clinic import Clinic
from app.models.user import User

router = APIRouter(tags=["billing"])


@router.get("/billing/ledger")
def get_ledger(
    limit: int = Query(200, ge=1, le=1000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    clinic = db.get(Clinic, user.clinic_id)
    entries = db.scalars(
        select(CreditLedgerEntry)
        .where(CreditLedgerEntry.clinic_id == user.clinic_id)
        .order_by(CreditLedgerEntry.created_at.desc(), CreditLedgerEntry.id.desc())
        .limit(limit)
    ).all()
    return {
        "balance": clinic.credits_balance if clinic else 0,
        "entries": [
            {
                "delta": entry.delta,
                "reason": entry.reason,
                "created_at": entry.created_at.isoformat(),
                "actor": entry.actor.name if entry.actor else "system",
            }
            for entry in entries
        ],
    }
