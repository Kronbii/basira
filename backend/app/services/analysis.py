"""Analysis job creation (credit decrement is transactional) and refunds."""
from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.analysis import AnalysisJob
from app.models.billing import CreditLedgerEntry
from app.models.clinic import Clinic
from app.models.study import Study
from app.models.user import User
from app.services import audit


def create_analysis_job(db: Session, actor: User, study: Study) -> AnalysisJob:
    if not study.images:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Study has no images to analyze — upload an image first",
        )
    clinic = db.get(Clinic, actor.clinic_id)
    if clinic is None or clinic.credits_balance < 1:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="No screening credits remaining — top up to continue",
        )

    job = AnalysisJob(
        id=str(uuid.uuid4()),
        clinic_id=actor.clinic_id,
        study_id=study.id,
        status="queued",
    )
    clinic.credits_balance -= 1
    db.add(job)
    db.add(
        CreditLedgerEntry(
            clinic_id=actor.clinic_id,
            delta=-1,
            reason=f"analysis:{job.id}",
            actor_id=actor.id,
        )
    )
    audit.log(
        db,
        clinic_id=actor.clinic_id,
        actor_id=actor.id,
        action="analysis.requested",
        entity_type="analysis",
        entity_id=job.id,
        meta={"study_id": study.id},
    )
    db.commit()
    db.refresh(job)
    return job


def refund_analysis(db: Session, job: AnalysisJob, reason: str) -> None:
    """Give the credit back after a failed job. Caller commits."""
    clinic = db.get(Clinic, job.clinic_id)
    if clinic is not None:
        clinic.credits_balance += 1
    db.add(
        CreditLedgerEntry(
            clinic_id=job.clinic_id, delta=1, reason=reason, actor_id=None
        )
    )
