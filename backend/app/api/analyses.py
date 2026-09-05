from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.core.labels import CANONICAL_LABELS
from app.core.security import get_current_user, role_required
from app.models.analysis import AnalysisJob, DoctorReview
from app.models.recall import RecallTask
from app.models.user import User
from app.schemas.analysis import ReviewRequest
from app.services import audit, licensing, recall_tasks

router = APIRouter(tags=["analyses"])


def _get_job_or_404(db: Session, user: User, analysis_id: str) -> AnalysisJob:
    job = db.get(AnalysisJob, analysis_id)
    if job is None or job.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found"
        )
    return job


def _review_dict(job: AnalysisJob) -> dict[str, Any]:
    review = job.review
    if review is None:
        return {
            "status": "pending",
            "label": None,
            "notes": None,
            "reviewer": None,
            "reviewed_at": None,
        }
    return {
        "status": review.status,
        "label": review.label,
        "notes": review.notes,
        "reviewer": review.reviewer.name if review.reviewer else None,
        "reviewed_at": review.reviewed_at.isoformat() if review.reviewed_at else None,
    }


def _summary(job: AnalysisJob) -> dict[str, Any]:
    consensus = job.consensus_json or {}
    patient = job.study.patient
    review = job.review
    return {
        "id": job.id,
        "study_id": job.study_id,
        "patient": {
            "id": patient.id,
            "first_name": patient.first_name,
            "last_name": patient.last_name,
        },
        "patient_name": f"{patient.first_name} {patient.last_name}",
        "status": job.status,
        "created_at": job.created_at.isoformat(),
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "modality": job.study.modality,
        "eye": job.study.eye,
        "top_label": consensus.get("top_label"),
        "urgency": consensus.get("urgency"),
        "verdict": consensus.get("verdict"),
        "referable": consensus.get("referable"),
        "agreement_score": consensus.get("agreement_score"),
        "review_status": review.status if review else "pending",
        "stub_mode": job.stub_mode,
    }


def _detail(job: AnalysisJob, db: Session | None = None) -> dict[str, Any]:
    study = job.study
    patient = study.patient
    result = job.result_json or {}
    models = result.get("results") if result else None
    # Additive M4 fields — every pre-existing key keeps its shape and meaning.
    licence_summary = licensing.summarize(models)
    recall: dict[str, Any] | None = None
    if db is not None:
        task = db.scalar(select(RecallTask).where(RecallTask.analysis_id == job.id))
        if task is not None:
            recall = recall_tasks.serialize(task)
    return {
        "id": job.id,
        "study_id": job.study_id,
        "patient": {
            "id": patient.id,
            "first_name": patient.first_name,
            "last_name": patient.last_name,
            "dob": patient.dob.isoformat(),
            "sex": patient.sex,
        },
        "status": job.status,
        "created_at": job.created_at.isoformat(),
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "modality": study.modality,
        "eye": study.eye,
        "image_urls": [f"/api/v1/assets/{image.path}" for image in study.images],
        "quality": job.quality_json,
        "models": models,
        "consensus": job.consensus_json,
        "review": _review_dict(job),
        "stub_mode": job.stub_mode,
        "error": job.error,
        # Per-council-member weight licence disclosure (app/services/licensing.py).
        "models_licensing": licence_summary["models"],
        "research_mode": licence_summary["research_mode"],
        "recall": recall,
    }


@router.get("/analyses")
def list_analyses(
    status_filter: str | None = Query(default=None, alias="status"),
    urgency: str | None = None,
    review: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = (
        select(AnalysisJob)
        .where(AnalysisJob.clinic_id == user.clinic_id)
        .order_by(AnalysisJob.created_at.desc(), AnalysisJob.id.desc())
    )
    if status_filter:
        stmt = stmt.where(AnalysisJob.status == status_filter)
    jobs = db.scalars(stmt).all()

    summaries: list[dict[str, Any]] = []
    for job in jobs:
        summary = _summary(job)
        if urgency and summary["urgency"] != urgency:
            continue
        if review and not (job.status == "done" and summary["review_status"] == review):
            continue
        summaries.append(summary)
        if len(summaries) >= limit:
            break
    return summaries


@router.get("/analyses/{analysis_id}")
def get_analysis(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _detail(_get_job_or_404(db, user, analysis_id), db)


@router.post("/analyses/{analysis_id}/review")
def review_analysis(
    analysis_id: str,
    body: ReviewRequest,
    user: User = Depends(role_required("doctor", "owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = _get_job_or_404(db, user, analysis_id)
    if job.status != "done":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analysis is not complete — it cannot be reviewed yet",
        )

    if body.label is not None and body.label not in CANONICAL_LABELS:
        raise HTTPException(
            status_code=422,
            detail=f"label must be one of: {', '.join(CANONICAL_LABELS)}",
        )
    if body.action == "override":
        if body.label is None:
            raise HTTPException(
                status_code=422,
                detail="An override requires a label",
            )
        label = body.label
    else:
        label = body.label or (job.consensus_json or {}).get("top_label")

    review = job.review
    if review is None:
        review = DoctorReview(analysis_id=job.id)
        db.add(review)
    review.status = "confirmed" if body.action == "confirm" else "overridden"
    review.label = label
    review.notes = body.notes
    review.reviewer_id = user.id
    review.reviewed_at = utcnow()
    db.flush()

    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action=f"analysis.review.{body.action}",
        entity_type="analysis",
        entity_id=job.id,
        meta={"label": label},
    )
    # Sign-off is what schedules the follow-up: no screened patient leaves the clinic
    # without a recall date, and the date on the PDF is the date on the worklist.
    task = recall_tasks.upsert_for_review(db, job, review, user.id)
    db.commit()
    db.refresh(job)
    db.refresh(task)
    result = _review_dict(job)
    result["recall"] = recall_tasks.serialize(task)
    return result
