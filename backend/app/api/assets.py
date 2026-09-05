from __future__ import annotations

import mimetypes

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse

from app.core.security import get_current_user_allow_query
from app.models.user import User
from app.services import storage

router = APIRouter(tags=["assets"])

# uploads/, reports/ and branding/ are laid out as <kind>/<clinic_id>/... — enforce
# tenancy on them so one clinic can never read another's images, PDFs or letterhead.
_CLINIC_SCOPED_PREFIXES = ("uploads", "reports", "branding")


@router.get("/assets/{path:path}")
def get_asset(
    path: str, user: User = Depends(get_current_user_allow_query)
) -> FileResponse:
    not_found = HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Asset not found"
    )
    parts = path.split("/")
    if parts and parts[0] in _CLINIC_SCOPED_PREFIXES:
        if len(parts) < 3 or parts[1] != str(user.clinic_id):
            raise not_found
    try:
        resolved = storage.resolve_asset(path)
    except storage.AssetNotFound:
        raise not_found from None
    media_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
    return FileResponse(resolved, media_type=media_type)
