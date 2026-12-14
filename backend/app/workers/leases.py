"""Claim and renew analysis jobs and guard writes by lease and case version."""

from datetime import timedelta
import logging
from threading import Event

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.database.models import Case, Job, new_id, now
from app.core.constants import FINAL_STATUSES
from app.core.time import utc
from app.services.audit import audit

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 4
LEASE_SECONDS = 15 * 60


def _eligible(instant):
    return or_(
        and_(Job.status == "queued", Job.available_at <= instant),
        and_(Job.status == "running", Job.lease_until <= instant),
    )


def claim_job(db: Session) -> tuple[str, str] | None:
    instant = now()
    eligibility = _eligible(instant)
    row = db.execute(
        select(Job.id, Job.case_id, Job.attempts)
        .join(Case, Case.id == Job.case_id)
        .where(eligibility)
        .order_by(Case.deadline_at, Job.created_at, Job.id)
        .limit(1)
        .with_for_update(of=Job, skip_locked=True)
    ).first()
    if row is None:
        return None

    job_id, case_id, attempts = row
    token = new_id()
    changes = {
        "status": "running", "attempts": Job.attempts + 1, "lease_token": token,
        "lease_until": instant + timedelta(seconds=LEASE_SECONDS), "error_code": None,
    }
    if attempts >= MAX_ATTEMPTS:
        changes = {
            "status": "failed", "lease_token": None, "lease_until": None,
            "error_code": "analysis_retry_limit",
        }
    result = db.execute(update(Job).where(Job.id == job_id, eligibility).values(**changes))
    if not result.rowcount:
        return None
    if attempts >= MAX_ATTEMPTS:
        audit(
            db, actor_id="analysis-worker", actor_role="system", action="analysis",
            case_id=case_id, outcome="failed", details={"code": "analysis_retry_limit"},
        )
        # Return the job ID for a separate transaction that can update the case without lock inversion.
        return job_id, ""
    return job_id, token


def claimed_rows(db: Session, job_id: str, token: str) -> tuple[Case | None, Job | None]:
    case_id = db.scalar(select(Job.case_id).where(Job.id == job_id))
    if case_id is None:
        return None, None
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update())
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if (
        job is None or job.status != "running" or job.lease_token != token
        or job.lease_until is None or utc(job.lease_until) <= now()
    ):
        return case, None
    return case, job


def release(job: Job, status: str) -> None:
    job.status = status
    job.lease_token = None
    job.lease_until = None


def is_stale(case: Case, job: Job) -> bool:
    return (
        case.merged_into is not None or case.document_version != job.document_version or case.status in FINAL_STATUSES
        or case.status in {"awaiting_second_review", "pended_info"}
    )


def keep_lease(session_factory, job_id: str, token: str, stop: Event) -> None:
    while not stop.wait(LEASE_SECONDS / 3):
        instant = now()
        try:
            with session_factory.begin() as db:
                result = db.execute(
                    update(Job)
                    .where(
                        Job.id == job_id, Job.status == "running", Job.lease_token == token,
                        Job.lease_until > instant,
                    )
                    .values(lease_until=instant + timedelta(seconds=LEASE_SECONDS))
                )
                if not result.rowcount:
                    return
        except Exception:
            logger.warning("Could not renew analysis lease; the worker will retry before expiry.")
