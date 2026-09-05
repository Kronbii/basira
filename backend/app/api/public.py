"""Unauthenticated report delivery — the only route in the app with no JWT.

Threat model: the token is the credential, so this endpoint must (a) never confirm the
existence of anything it will not serve, (b) never echo clinic or patient data in an
error, and (c) resist enumeration. Hence one generic 404 for "unknown or revoked", a 410
only for a link that genuinely existed and aged out, and a per-IP token bucket in front
of all of it.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.models.report import Report
from app.services import audit, shares, storage
from app.services.ratelimit import PUBLIC_REPORT_LIMITER

router = APIRouter(tags=["public"])

_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="This link is not valid"
)
_GONE = HTTPException(
    status_code=status.HTTP_410_GONE, detail="This link has expired"
)


def _client_key(request: Request) -> str:
    client = request.client
    return client.host if client and client.host else "unknown"


@router.get("/public/reports/{token}")
def public_report(
    token: str, request: Request, db: Session = Depends(get_db)
) -> FileResponse:
    if not PUBLIC_REPORT_LIMITER.allow(_client_key(request)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests — please try again shortly",
        )

    share = shares.by_token(db, token)
    if share is None or share.is_revoked():
        raise _NOT_FOUND
    if share.is_expired():
        raise _GONE

    report = db.get(Report, share.report_id)
    if report is None:
        raise _NOT_FOUND
    try:
        path = storage.resolve_asset(report.path)
    except storage.AssetNotFound:
        raise _NOT_FOUND from None

    share.view_count += 1
    share.last_viewed_at = utcnow()
    audit.log(
        db,
        clinic_id=share.clinic_id,
        actor_id=None,
        action="report.share.viewed",
        entity_type="report_share",
        entity_id=share.id,
        meta={
            "report_id": report.id,
            "view_count": share.view_count,
            "client": _client_key(request),
        },
    )
    db.commit()

    return FileResponse(
        path,
        media_type="application/pdf",
        headers={
            # Inline: the patient opens it in the WhatsApp/phone browser viewer.
            "Content-Disposition": 'inline; filename="report.pdf"',
            "Cache-Control": "no-store, private",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )
