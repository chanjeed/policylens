"""Queue case analysis and retry failed jobs."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import WorkflowError
from app.database.models import Analysis, Case, Job, now
from ..audit import audit
from .common import locked_case


def requeue_job(db: Session, job: Job, *, actor_id: str, actor_role: str) -> None:
    """Reset a locked, failed job without changing the case or its deadline."""
    job.status = "queued"
    job.lease_token = job.lease_until = job.error_code = None
    job.available_at = now()
    job.attempts = 0
    audit(db, actor_id=actor_id, actor_role=actor_role, action="analysis", case_id=job.case_id,
          outcome="requeued", details={"document_version": job.document_version})


def retry_analysis(db: Session, *, case_id: str, document_version: int, actor_id: str, actor_role: str) -> None:
    case = locked_case(db, case_id)
    if case.document_version != document_version or case.status != "needs_review":
        raise WorkflowError(409, "analysis_retry_unavailable")
    job = db.scalar(select(Job).where(
        Job.case_id == case.id, Job.document_version == document_version, Job.status == "failed",
    ).with_for_update())
    if job is None or db.scalar(select(Analysis.id).where(
        Analysis.case_id == case.id, Analysis.document_version == document_version,
    )):
        raise WorkflowError(409, "analysis_retry_unavailable")
    requeue_job(db, job, actor_id=actor_id, actor_role=actor_role)


def queue_analysis(db: Session, case: Case) -> None:
    case.status = "needs_review" if "attachments" in case.missing_fields else "received"
    db.add(Job(case_id=case.id, document_version=case.document_version))
