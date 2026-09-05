"""Analysis worker: polls queued jobs, calls the ML service, stores results.

Run alongside the API:  python -m app.workers.runner
"""
from __future__ import annotations

import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker, init_db, utcnow
from app.models.analysis import AnalysisJob, DoctorReview
from app.services import audit, mlclient
from app.services.analysis import refund_analysis

log = logging.getLogger("basira.worker")

POLL_INTERVAL_SECONDS = 2.0
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS: list[float] = [1.0, 3.0]


def _claim_next(db: Session) -> AnalysisJob | None:
    job = db.scalars(
        select(AnalysisJob)
        .where(AnalysisJob.status == "queued")
        .order_by(AnalysisJob.created_at, AnalysisJob.id)
        .limit(1)
    ).first()
    if job is None:
        return None
    job.status = "running"
    job.started_at = utcnow()
    db.commit()
    return job


def _analyze_with_retries(db: Session, job: AnalysisJob, image_path: str, modality: str) -> dict:
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        job.attempts = attempt + 1
        try:
            return mlclient.analyze(image_path, modality)
        except mlclient.MLServiceError as exc:
            last_error = exc
            db.commit()  # persist the attempt count
            log.warning("analysis %s attempt %d failed: %s", job.id, attempt + 1, exc)
            if attempt < MAX_ATTEMPTS - 1:
                backoff = RETRY_BACKOFF_SECONDS[min(attempt, len(RETRY_BACKOFF_SECONDS) - 1)]
                time.sleep(backoff)
    assert last_error is not None
    raise last_error


def process_job(db: Session, job: AnalysisJob) -> None:
    study = job.study
    try:
        if not study.images:
            raise RuntimeError("Study has no images to analyze")
        image = study.images[0]
        data = _analyze_with_retries(db, job, image.path, study.modality)

        results = data.get("results") or []
        job.result_json = data
        job.quality_json = data.get("quality")
        job.consensus_json = data.get("consensus")
        job.stub_mode = any(bool(r.get("stub")) for r in results)
        job.status = "done"
        job.completed_at = utcnow()
        job.error = None
        if job.review is None:
            db.add(DoctorReview(analysis_id=job.id, status="pending"))
        audit.log(
            db,
            clinic_id=job.clinic_id,
            actor_id=None,
            action="analysis.completed",
            entity_type="analysis",
            entity_id=job.id,
            meta={"verdict": (job.consensus_json or {}).get("verdict")},
        )
        log.info("analysis %s done (%s)", job.id, (job.consensus_json or {}).get("top_label"))
    except Exception as exc:
        job.status = "failed"
        job.error = str(exc)[:1000]
        job.completed_at = utcnow()
        refund_analysis(db, job, reason=f"refund:analysis_failed:{job.id}")
        audit.log(
            db,
            clinic_id=job.clinic_id,
            actor_id=None,
            action="analysis.failed",
            entity_type="analysis",
            entity_id=job.id,
            meta={"error": job.error},
        )
        log.error("analysis %s failed: %s", job.id, exc)
    db.commit()


def run_once(db: Session | None = None) -> int:
    """Process every currently-queued job; returns how many were processed."""
    own_session = db is None
    if own_session:
        db = get_sessionmaker()()
    try:
        processed = 0
        while True:
            job = _claim_next(db)
            if job is None:
                break
            process_job(db, job)
            processed += 1
        return processed
    finally:
        if own_session:
            db.close()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    init_db()
    log.info("worker started — polling every %.1fs", POLL_INTERVAL_SECONDS)
    while True:
        try:
            processed = run_once()
        except Exception:
            log.exception("worker tick crashed")
            processed = 0
        if processed == 0:
            time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
