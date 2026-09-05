from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user
from app.models.patient import Patient
from app.models.study import ImageAsset, Study
from app.models.user import User
from app.schemas.study import StudyCreate
from app.services import audit, storage
from app.services.analysis import create_analysis_job

router = APIRouter(tags=["studies"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
_CHUNK = 1024 * 1024
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/tiff"}


def _get_study_or_404(db: Session, user: User, study_id: int) -> Study:
    study = db.get(Study, study_id)
    if study is None or study.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Study not found"
        )
    return study


def _study_out(study: Study) -> dict[str, Any]:
    return {
        "id": study.id,
        "patient_id": study.patient_id,
        "modality": study.modality,
        "eye": study.eye,
        "notes": study.notes,
        "created_at": study.created_at,
        "created_by": study.created_by,
        "images": [
            {
                "id": image.id,
                "url": f"/api/v1/assets/{image.path}",
                "original_filename": image.original_filename,
                "content_type": image.content_type,
                "size_bytes": image.size_bytes,
                "created_at": image.created_at,
            }
            for image in study.images
        ],
    }


@router.post("/studies", status_code=status.HTTP_201_CREATED)
def create_study(
    body: StudyCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    patient = db.get(Patient, body.patient_id)
    if patient is None or patient.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found"
        )
    study = Study(
        clinic_id=user.clinic_id,
        patient_id=patient.id,
        modality=body.modality,
        eye=body.eye,
        notes=body.notes,
        created_by=user.id,
    )
    db.add(study)
    db.flush()
    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action="study.created",
        entity_type="study",
        entity_id=study.id,
        meta={"patient_id": patient.id, "modality": body.modality, "eye": body.eye},
    )
    db.commit()
    db.refresh(study)
    return _study_out(study)


@router.get("/studies/{study_id}")
def get_study(
    study_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _study_out(_get_study_or_404(db, user, study_id))


@router.post("/studies/{study_id}/images")
async def upload_study_image(
    study_id: int,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    study = _get_study_or_404(db, user, study_id)

    filename = file.filename or "image"
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in ALLOWED_EXTENSIONS and file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported image type — use JPEG, PNG or TIFF",
        )

    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_CHUNK):
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="File exceeds the 50MB upload limit",
            )
        chunks.append(chunk)
    if total == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty"
        )

    rel_path = storage.save_bytes(user.clinic_id, study.id, filename, b"".join(chunks))
    asset = ImageAsset(
        study_id=study.id,
        clinic_id=user.clinic_id,
        path=rel_path,
        original_filename=filename[:255],
        content_type=file.content_type or "application/octet-stream",
        size_bytes=total,
    )
    db.add(asset)
    db.flush()
    audit.log(
        db,
        clinic_id=user.clinic_id,
        actor_id=user.id,
        action="image.uploaded",
        entity_type="image",
        entity_id=asset.id,
        meta={"study_id": study.id, "size_bytes": total},
    )
    db.commit()
    db.refresh(asset)
    return {"image_id": asset.id, "url": f"/api/v1/assets/{rel_path}"}


@router.post("/studies/{study_id}/analyze", status_code=status.HTTP_202_ACCEPTED)
def analyze_study(
    study_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    study = _get_study_or_404(db, user, study_id)
    job = create_analysis_job(db, user, study)
    return {"analysis_id": job.id}
