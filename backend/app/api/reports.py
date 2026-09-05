from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import get_current_user, get_current_user_allow_query
from app.models.analysis import AnalysisJob
from app.models.report import Report
from app.models.user import User
from app.schemas.analysis import ReportRequest
from app.services import reportgen, storage

router = APIRouter(tags=["reports"])


def get_job_or_404(db: Session, user: User, analysis_id: str) -> AnalysisJob:
    job = db.get(AnalysisJob, analysis_id)
    if job is None or job.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found"
        )
    return job


def require_done(job: AnalysisJob) -> AnalysisJob:
    if job.status != "done":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Analysis is not complete — a report cannot be generated yet",
        )
    return job


def report_url(report: Report) -> str:
    return f"/api/v1/reports/{report.id}.pdf"


@router.post("/analyses/{analysis_id}/report", status_code=status.HTTP_201_CREATED)
def create_report(
    analysis_id: str,
    body: ReportRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = require_done(get_job_or_404(db, user, analysis_id))
    report = reportgen.generate_report(db, job, body.lang, user, kind=body.kind)
    return {
        "report_id": report.id,
        "url": report_url(report),
        # `lang` echoes what was actually rendered: an Arabic request degrades to French
        # if the Arabic font or its shaping libraries are unavailable.
        "lang": report.lang,
        "kind": report.kind,
    }


@router.get("/reports/{report_id}.pdf")
def get_report_pdf(
    report_id: str,
    user: User = Depends(get_current_user_allow_query),
    db: Session = Depends(get_db),
) -> FileResponse:
    report = db.get(Report, report_id)
    if report is None or report.clinic_id != user.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report not found"
        )
    try:
        path = storage.resolve_asset(report.path)
    except storage.AssetNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Report file not found"
        ) from None
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"basira-report-{report_id}.pdf",
    )
