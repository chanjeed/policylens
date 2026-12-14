"""Retry failed analysis jobs and flag exhausted cases for review."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Case, Job, now
from app.core.constants import FINAL_STATUSES
from app.services.audit import audit
from app.services.cases.analysis_jobs import requeue_job
from .leases import MAX_ATTEMPTS, claimed_rows, is_stale, release


def fail_job(db: Session, job_id: str, token: str) -> None:
    case, job = claimed_rows(db, job_id, token)
    if case is None or job is None:
        return
    if is_stale(case, job):
        release(job, "superseded")
        return
    job.error_code = "analysis_unavailable"
    if job.attempts >= MAX_ATTEMPTS:
        release(job, "failed")
    else:
        job.available_at = now() + timedelta(seconds=2 ** job.attempts)
        release(job, "queued")
    case.status = "needs_review"
    audit(
        db, actor_id="analysis-worker", actor_role="system", action="analysis", case_id=case.id,
        outcome="failed" if job.status == "failed" else "retry_scheduled",
        details={"document_version": job.document_version, "attempt": job.attempts, "code": job.error_code},
    )


def mark_exhausted_case(db: Session, job_id: str) -> None:
    case_id = db.scalar(select(Job.case_id).where(Job.id == job_id))
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update())
    job = db.get(Job, job_id)
    if case and job and not is_stale(case, job):
        case.status = "needs_review"


def requeue_failed_jobs(db: Session, case_ids: list[str]) -> int:
    jobs = db.scalars(
        select(Job).join(Case, Case.id == Job.case_id)
        .where(
            Job.status == "failed", Job.case_id.in_(case_ids), Job.document_version == Case.document_version,
            Case.status.not_in(FINAL_STATUSES | {"awaiting_second_review", "pended_info"}),
        )
        .order_by(Case.deadline_at, Job.created_at, Job.id)
        .with_for_update(of=Job, skip_locked=True)
    ).all()
    for job in jobs:
        requeue_job(db, job, actor_id="analysis-operator", actor_role="system")
    return len(jobs)
