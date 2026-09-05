from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.models.analysis import AnalysisJob
from app.models.patient import Patient
from app.models.study import Study
from app.models.user import User
from app.schemas.patient import PatientCreate, PatientOut, PatientUpdate
from app.services import audit

router = APIRouter(tags=["patients"])


def _get_patient_or_404(db: Session, user: User, patient_id: int) -> Patient:
    patient = db.get(Patient, patient_id)
    if patient is None or patient.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found"
        )
    return patient


@router.get("/patients", response_model=list[PatientOut])
def list_patients(
    q: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Patient]:
    stmt = (
        select(Patient)
        .where(Patient.clinic_id == user.clinic_id)
        .order_by(Patient.created_at.desc(), Patient.id.desc())
        .limit(limit)
    )
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Patient.first_name.ilike(like),
                Patient.last_name.ilike(like),
                Patient.national_id.ilike(like),
                Patient.phone.ilike(like),
            )
        )
    return list(db.scalars(stmt))


@router.post("/patients", response_model=PatientOut, status_code=status.HTTP_201_CREATED)
def create_patient(
    body: PatientCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Patient:
    patient = Patient(clinic_id=user.clinic_id, **body.model_dump())
    db.add(patient)
    db.flush()
    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action="patient.created",
        entity_type="patient",
        entity_id=patient.id,
    )
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/patients/{patient_id}", response_model=PatientOut)
def get_patient(
    patient_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Patient:
    return _get_patient_or_404(db, user, patient_id)


@router.put("/patients/{patient_id}", response_model=PatientOut)
def update_patient(
    patient_id: int,
    body: PatientUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Patient:
    patient = _get_patient_or_404(db, user, patient_id)
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(patient, field, value)
    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action="patient.updated",
        entity_type="patient",
        entity_id=patient.id,
        meta={"fields": sorted(changes)},
    )
    db.commit()
    db.refresh(patient)
    return patient


@router.get("/patients/{patient_id}/timeline")
def patient_timeline(
    patient_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    patient = _get_patient_or_404(db, user, patient_id)
    studies = db.scalars(
        select(Study)
        .where(Study.patient_id == patient.id, Study.clinic_id == user.clinic_id)
        .order_by(Study.created_at.desc(), Study.id.desc())
    ).all()

    entries: list[dict[str, Any]] = []
    for study in studies:
        latest: AnalysisJob | None = None
        for job in study.analyses:
            if latest is None or job.created_at > latest.created_at:
                latest = job
        latest_summary = None
        if latest is not None:
            consensus = latest.consensus_json or {}
            review = latest.review
            latest_summary = {
                "id": latest.id,
                "status": latest.status,
                "created_at": latest.created_at,
                "completed_at": latest.completed_at,
                "top_label": consensus.get("top_label"),
                "urgency": consensus.get("urgency"),
                "verdict": consensus.get("verdict"),
                "review_status": review.status if review else "pending",
            }
        entries.append(
            {
                "study": {
                    "id": study.id,
                    "modality": study.modality,
                    "eye": study.eye,
                    "notes": study.notes,
                    "created_at": study.created_at,
                    "image_count": len(study.images),
                },
                "latest_analysis": latest_summary,
            }
        )
    return entries
