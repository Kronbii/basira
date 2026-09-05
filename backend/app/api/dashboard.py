from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.core.security import get_current_user
from app.models.analysis import AnalysisJob, DoctorReview
from app.models.clinic import Clinic
from app.models.user import User

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/stats")
def dashboard_stats(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, Any]:
    now = utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = today_start.replace(day=1)

    month_jobs = db.scalars(
        select(AnalysisJob).where(
            AnalysisJob.clinic_id == user.clinic_id,
            AnalysisJob.created_at >= month_start,
        )
    ).all()

    screenings_today = sum(1 for j in month_jobs if j.created_at >= today_start)
    referable_month = 0
    urgency_breakdown = {"routine": 0, "soon": 0, "urgent": 0}
    for job in month_jobs:
        if job.status != "done":
            continue
        consensus = job.consensus_json or {}
        if consensus.get("referable"):
            referable_month += 1
        urgency = consensus.get("urgency")
        if urgency in urgency_breakdown:
            urgency_breakdown[urgency] += 1

    pending_reviews = db.scalar(
        select(func.count())
        .select_from(DoctorReview)
        .join(AnalysisJob, DoctorReview.analysis_id == AnalysisJob.id)
        .where(
            AnalysisJob.clinic_id == user.clinic_id,
            AnalysisJob.status == "done",
            DoctorReview.status == "pending",
        )
    )

    clinic = db.get(Clinic, user.clinic_id)

    recent_jobs = db.scalars(
        select(AnalysisJob)
        .where(AnalysisJob.clinic_id == user.clinic_id)
        .order_by(AnalysisJob.created_at.desc(), AnalysisJob.id.desc())
        .limit(10)
    ).all()
    recent = []
    for job in recent_jobs:
        consensus = job.consensus_json or {}
        patient = job.study.patient
        recent.append(
            {
                "id": job.id,
                "patient_name": f"{patient.first_name} {patient.last_name}",
                "created_at": job.created_at.isoformat(),
                "status": job.status,
                "top_label": consensus.get("top_label"),
                "urgency": consensus.get("urgency"),
                "verdict": consensus.get("verdict"),
            }
        )

    return {
        "screenings_today": screenings_today,
        "screenings_month": len(month_jobs),
        "referable_month": referable_month,
        "pending_reviews": pending_reviews or 0,
        "credits_remaining": clinic.credits_balance if clinic else 0,
        "urgency_breakdown": urgency_breakdown,
        "recent": recent,
    }
