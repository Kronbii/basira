"""The recall worklist: who to call this week, and what it is worth."""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.models.clinic import Clinic
from app.models.recall import RECALL_CHANNELS, RECALL_STATUSES, RecallTask
from app.models.user import User
from app.schemas.recall import RecallUpdate
from app.services import audit, recall_tasks

router = APIRouter(tags=["recalls"])


@router.get("/recalls")
def list_recalls(
    status_filter: str | None = Query(default=None, alias="status"),
    due_before: date | None = Query(default=None),
    overdue: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    tasks = recall_tasks.list_tasks(
        db,
        user.clinic_id,
        status=status_filter,
        due_before=due_before,
        overdue=overdue,
        limit=limit,
    )
    return [recall_tasks.serialize(task) for task in tasks]


@router.get("/recalls/stats")
def recall_stats(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Owner-facing ROI: how much follow-up revenue the worklist is carrying."""
    clinic = db.get(Clinic, user.clinic_id)
    return recall_tasks.stats(db, clinic)


@router.patch("/recalls/{recall_id}")
def update_recall(
    recall_id: int,
    body: RecallUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = db.get(RecallTask, recall_id)
    if task is None or task.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recall not found"
        )

    new_status = recall_tasks.normalize_status(body.status)
    if body.status is not None and new_status is None:
        raise HTTPException(
            status_code=422,
            detail=f"status must be one of: {', '.join(RECALL_STATUSES)}",
        )
    new_channel = recall_tasks.normalize_channel(body.channel)
    if body.channel is not None and new_channel is None:
        raise HTTPException(
            status_code=422,
            detail=f"channel must be one of: {', '.join(RECALL_CHANNELS)}",
        )

    recall_tasks.apply_update(
        task, status=new_status, channel=new_channel, notes=body.notes
    )
    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action="recall.updated",
        entity_type="recall",
        entity_id=task.id,
        meta={"status": task.status, "channel": task.channel},
    )
    db.commit()
    db.refresh(task)
    return recall_tasks.serialize(task)
