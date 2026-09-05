"""Report delivery: expiring public links and WhatsApp deep links.

Nothing is sent server-side. The backend mints a link and pre-formats a message; the
clinic's own WhatsApp does the sending, which keeps Basira out of WhatsApp Business API
onboarding and out of being the sender of record for patient health data
(docs/RESEARCH.md §4).
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.core.security import get_current_user, role_required
from app.models.analysis import AnalysisJob
from app.models.clinic import Clinic
from app.models.recall import RecallTask
from app.models.report import Report
from app.models.share import ReportShare
from app.models.user import User
from app.schemas.analysis import ShareRequest
from app.services import audit, recall_tasks, reportgen, shares, storage, whatsapp
from app.services.report_strings import strings
from app.api.reports import get_job_or_404, require_done

router = APIRouter(tags=["sharing"])


def _get_report_or_404(db: Session, user: User, report_id: str) -> Report:
    report = db.get(Report, report_id)
    if report is None or report.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report not found"
        )
    return report


@router.post("/reports/{report_id}/share", status_code=status.HTTP_201_CREATED)
def create_share_link(
    report_id: str,
    body: ShareRequest | None = None,
    user: User = Depends(role_required("doctor", "owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    report = _get_report_or_404(db, user, report_id)
    share = shares.create(db, report, user, body.expires_in_days if body else None)
    audit.log(
        db,
        clinic_id=report.clinic_id,
        actor_id=user.id,
        action="report.share.created",
        entity_type="report_share",
        entity_id=share.id,
        meta={
            "report_id": report.id,
            "analysis_id": report.analysis_id,
            "expires_at": share.expires_at.isoformat(),
        },
    )
    db.commit()
    db.refresh(share)
    return shares.serialize(share, report)


@router.delete("/reports/{report_id}/share/{share_id}")
def revoke_share_link(
    report_id: str,
    share_id: str,
    user: User = Depends(role_required("doctor", "owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    report = _get_report_or_404(db, user, report_id)
    share = db.get(ReportShare, share_id)
    if share is None or share.report_id != report.id or share.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Share link not found"
        )
    if not share.is_revoked():
        share.revoked_at = utcnow()
        audit.log(
            db,
            clinic_id=report.clinic_id,
            actor_id=user.id,
            action="report.share.revoked",
            entity_type="report_share",
            entity_id=share.id,
            meta={"report_id": report.id},
        )
        db.commit()
        db.refresh(share)
    return shares.serialize(share, report)


@router.get("/analyses/{analysis_id}/shares")
def list_analysis_shares(
    analysis_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    job = get_job_or_404(db, user, analysis_id)
    return [
        shares.serialize(share)
        for share in shares.for_analysis(db, job.id, user.clinic_id)
    ]


def _report_for(
    db: Session, job: AnalysisJob, lang: str, kind: str, actor: User
) -> Report:
    """Reuse the newest report of this language+kind, or render one now."""
    existing = db.scalar(
        select(Report)
        .where(
            Report.analysis_id == job.id,
            Report.clinic_id == job.clinic_id,
            Report.lang == reportgen.resolve_lang(lang),
            Report.kind == reportgen.resolve_kind(kind),
        )
        .order_by(Report.created_at.desc())
    )
    if existing is not None:
        try:
            storage.resolve_asset(existing.path)
            return existing
        except storage.AssetNotFound:
            pass  # file vanished (restored DB, cleaned volume) — render it again
    return reportgen.generate_report(db, job, lang, actor, kind=kind)


@router.get("/analyses/{analysis_id}/whatsapp")
def whatsapp_link(
    analysis_id: str,
    lang: Literal["en", "fr", "ar"] = Query(default="en"),
    kind: Literal["clinical", "patient"] = Query(default="patient"),
    user: User = Depends(role_required("doctor", "owner")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Build a `wa.me` deep link carrying a share link to this analysis's report.

    The message never states the finding: it carries the link, so the diagnosis lives
    behind an expiring, revocable URL instead of in a chat log.
    """
    job = require_done(get_job_or_404(db, user, analysis_id))
    report = _report_for(db, job, lang, kind, user)
    share = shares.active_for_report(db, report.id)
    if share is None:
        share = shares.create(db, report, user)
        audit.log(
            db,
            clinic_id=report.clinic_id,
            actor_id=user.id,
            action="report.share.created",
            entity_type="report_share",
            entity_id=share.id,
            meta={"report_id": report.id, "analysis_id": job.id, "channel": "whatsapp"},
        )
        db.commit()
        db.refresh(share)

    clinic = db.get(Clinic, job.clinic_id)
    patient = job.study.patient
    s = strings(report.lang)
    plan = recall_tasks.plan_for_job(job)
    task = db.scalar(select(RecallTask).where(RecallTask.analysis_id == job.id))
    due = task.due_date if task is not None else plan.due_date()
    follow_up = f"{due.isoformat()} ({s[f'interval_{plan.interval_label}']})"

    share_url = shares.public_url(share.token)
    message = whatsapp.build_message(
        report.lang,
        patient=patient.first_name,
        clinic=clinic.name if clinic else "Basira",
        link=share_url,
        follow_up=follow_up,
        expires=share.expires_at.date().isoformat(),
    )
    phone = whatsapp.normalize_lebanon_phone(patient.phone)
    return {
        # Without a usable number the link still opens WhatsApp with the message ready
        # and lets the clinician pick the contact.
        "wa_url": whatsapp.wa_me_url(phone, message)
        or whatsapp.wa_me_url_no_recipient(message),
        "message_preview": message,
        "share_url": share_url,
        "expires_at": share.expires_at.isoformat(),
        "phone_e164": phone,
        "report_id": report.id,
        "lang": report.lang,
        "kind": report.kind,
    }
