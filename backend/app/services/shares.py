"""Expiring public share links for report PDFs.

A patient in Lebanon reads their report on a phone, in WhatsApp, usually without an
account anywhere. So the link itself is the credential: 256 bits from
`secrets.token_urlsafe(32)`, scoped to exactly one report PDF, expiring by default after
`SHARE_LINK_DEFAULT_DAYS`, revocable at any time, and counted on every view so the clinic
(the data controller under Law 81/2018) can show who saw what.

Nothing about the clinic or the patient is exposed by an *invalid* link: unknown, revoked
and expired tokens all answer with a bare status code and a generic message.
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import utcnow
from app.models.report import Report
from app.models.share import ReportShare
from app.models.user import User

TOKEN_BYTES = 32


def public_url(token: str) -> str:
    """Absolute link handed to the patient. `PUBLIC_BASE_URL` must be phone-reachable."""
    base = get_settings().PUBLIC_BASE_URL.rstrip("/")
    return f"{base}/public/reports/{token}"


def clamp_days(days: int | None) -> int:
    settings = get_settings()
    value = settings.SHARE_LINK_DEFAULT_DAYS if days is None else days
    return max(1, min(int(value), settings.SHARE_LINK_MAX_DAYS))


def create(db: Session, report: Report, actor: User, days: int | None = None) -> ReportShare:
    """Mint a share link. The caller commits."""
    share = ReportShare(
        report_id=report.id,
        clinic_id=report.clinic_id,
        token=secrets.token_urlsafe(TOKEN_BYTES),
        expires_at=utcnow() + timedelta(days=clamp_days(days)),
        created_by=actor.id,
    )
    db.add(share)
    db.flush()
    return share


def by_token(db: Session, token: str) -> ReportShare | None:
    if not token:
        return None
    return db.scalar(select(ReportShare).where(ReportShare.token == token))


def active_for_report(db: Session, report_id: str) -> ReportShare | None:
    """The newest live (not revoked, not expired) link for a report, if any."""
    now = utcnow()
    return db.scalar(
        select(ReportShare)
        .where(
            ReportShare.report_id == report_id,
            ReportShare.revoked_at.is_(None),
            ReportShare.expires_at > now,
        )
        .order_by(ReportShare.created_at.desc())
    )


def for_analysis(db: Session, analysis_id: str, clinic_id: int) -> list[ReportShare]:
    return list(
        db.scalars(
            select(ReportShare)
            .join(Report, Report.id == ReportShare.report_id)
            .where(Report.analysis_id == analysis_id, ReportShare.clinic_id == clinic_id)
            .order_by(ReportShare.created_at.desc())
        ).all()
    )


def serialize(share: ReportShare, report: Report | None = None) -> dict[str, Any]:
    report = report or share.report
    return {
        "id": share.id,
        "share_id": share.id,
        "report_id": share.report_id,
        "share_url": public_url(share.token),
        "token": share.token,
        "expires_at": share.expires_at.isoformat(),
        "created_at": share.created_at.isoformat(),
        "view_count": share.view_count,
        "revoked": share.is_revoked(),
        "expired": share.is_expired(),
        "lang": report.lang if report else None,
        "kind": report.kind if report else None,
    }
