from __future__ import annotations

import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user, role_required
from app.models.clinic import Clinic
from app.models.user import User
from app.schemas.clinic import ClinicOut, ClinicUpdate
from app.services import audit, storage

router = APIRouter(tags=["clinics"])

# A report header logo — not a scan. 2 MB is generous for a PNG/JPEG letterhead mark and
# small enough that an oversized upload is rejected before it is read into memory.
MAX_LOGO_BYTES = 2 * 1024 * 1024
_CHUNK = 256 * 1024
ALLOWED_LOGO_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg"}
_PIL_SUFFIX = {"PNG": ".png", "JPEG": ".jpg"}


def clinic_out(clinic: Clinic) -> ClinicOut:
    out = ClinicOut.model_validate(clinic)
    out.logo_url = f"/api/v1/assets/{clinic.logo_path}" if clinic.logo_path else None
    return out


@router.get("/clinics/me", response_model=ClinicOut)
def get_my_clinic(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> ClinicOut:
    return clinic_out(db.get(Clinic, user.clinic_id))


@router.put("/clinics/me", response_model=ClinicOut)
def update_my_clinic(
    body: ClinicUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClinicOut:
    clinic = db.get(Clinic, user.clinic_id)
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(clinic, field, value)
    audit.log(
        db,
        clinic_id=clinic.id,
        actor_id=user.id,
        action="clinic.updated",
        entity_type="clinic",
        entity_id=clinic.id,
        meta={"fields": sorted(changes)},
    )
    db.commit()
    db.refresh(clinic)
    return clinic_out(clinic)


@router.post("/clinics/me/logo", response_model=ClinicOut)
async def upload_clinic_logo(
    file: UploadFile = File(...),
    user: User = Depends(role_required("owner")),
    db: Session = Depends(get_db),
) -> ClinicOut:
    """Replace the clinic's report letterhead logo (owner only, PNG/JPEG, ≤2 MB)."""
    if (file.content_type or "").lower() not in ALLOWED_LOGO_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Logo must be a PNG or JPEG image",
        )

    content = bytearray()
    while chunk := await file.read(_CHUNK):
        content.extend(chunk)
        if len(content) > MAX_LOGO_BYTES:
            raise HTTPException(
                status_code=413,  # Content Too Large
                detail="Logo is larger than the 2 MB limit",
            )
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Empty upload"
        )

    # Trust the pixels, not the declared content type: a renamed .exe must not land in
    # DATA_DIR and then be handed back by the asset route.
    try:
        with Image.open(io.BytesIO(bytes(content))) as image:
            image_format = (image.format or "").upper()
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File is not a readable PNG or JPEG image",
        ) from None
    if image_format not in _PIL_SUFFIX:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Logo must be a PNG or JPEG image",
        )

    clinic = db.get(Clinic, user.clinic_id)
    clinic.logo_path = storage.save_branding_logo(
        clinic.id, _PIL_SUFFIX[image_format], bytes(content)
    )
    audit.log(
        db,
        clinic_id=clinic.id,
        actor_id=user.id,
        action="clinic.logo.uploaded",
        entity_type="clinic",
        entity_id=clinic.id,
        meta={"bytes": len(content), "format": image_format},
    )
    db.commit()
    db.refresh(clinic)
    return clinic_out(clinic)


@router.delete("/clinics/me/logo", response_model=ClinicOut)
def delete_clinic_logo(
    user: User = Depends(role_required("owner")),
    db: Session = Depends(get_db),
) -> ClinicOut:
    """Take the letterhead logo off every future report (owner only, idempotent).

    `PUT /clinics/me` deliberately cannot clear it: the logo is a stored file, not a
    text field, so removal has to delete the bytes as well as the reference.
    """
    clinic = db.get(Clinic, user.clinic_id)
    had_logo = bool(clinic.logo_path)
    storage.delete_branding_logo(clinic.id)
    clinic.logo_path = None
    if had_logo:
        audit.log(
            db,
            clinic_id=clinic.id,
            actor_id=user.id,
            action="clinic.logo.removed",
            entity_type="clinic",
            entity_id=clinic.id,
            meta={},
        )
    db.commit()
    db.refresh(clinic)
    return clinic_out(clinic)
