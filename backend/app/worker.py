"""Deadline-prioritized analysis worker with recoverable PostgreSQL leases."""

from collections.abc import Callable
import argparse
from datetime import timedelta
import json
import logging
import os
import re
from threading import Event, Thread
import time

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from . import analysis, content_match
from .db import SessionLocal
from .models import Analysis, Case, Document, Job, PolicyVersion, new_id, now
from .policy_index import process_index_once, search_index
from .policy_library import published_policies
from .workflow import FINAL_STATUSES, URGENCY_HOURS, audit, reconcile_fax, utc


logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 4
LEASE_SECONDS = 15 * 60
MIN_EXPEDITED_CONFIDENCE = 0.85
MASKED_PROMPT_LABELS = {
    "coverage criteria assessment with clinical evidence omitted",
    "evidence passage embedding with clinical text omitted",
}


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


def _claimed_rows(db: Session, job_id: str, token: str) -> tuple[Case | None, Job | None]:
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


def _release(job: Job, status: str) -> None:
    job.status = status
    job.lease_token = None
    job.lease_until = None


def _stale(case: Case, job: Job) -> bool:
    return (
        case.merged_into is not None or case.document_version != job.document_version or case.status in FINAL_STATUSES
        or case.status in {"awaiting_second_review", "pended_info"}
    )


def _snapshot(db: Session, job_id: str, token: str) -> tuple[dict, list[dict]] | None:
    case, job = _claimed_rows(db, job_id, token)
    if case is None or job is None:
        return None
    if _stale(case, job):
        _release(job, "superseded")
        return None
    case.status = "analyzing"

    fields = (
        "id", "provider_id", "member_id", "service_code", "plan_id", "policy_id",
        "estimated_cost", "urgency", "document_version", "extracted", "missing_fields",
    )
    snapshot = {key: getattr(case, key) for key in fields}
    snapshot["received_at"] = utc(case.received_at).isoformat()
    snapshot["deadline_at"] = utc(case.deadline_at).isoformat()
    documents = [
        {"id": row.id, "filename": row.filename, "data": row.data, "version": row.version, "kind": row.kind}
        for row in db.scalars(
            select(Document).where(Document.case_id == case.id, Document.version <= job.document_version)
            .order_by(Document.version, Document.created_at, Document.id)
        )
    ]
    return snapshot, documents


def _shorten_deadline(case: Case, extracted: dict) -> None:
    urgency = extracted.get("urgency")
    if not isinstance(urgency, dict) or urgency.get("value") not in {"urgent", "expedited"}:
        return
    confidence = urgency.get("confidence", 0)
    if type(confidence) not in {float, int} or confidence < MIN_EXPEDITED_CONFIDENCE:
        return
    case.urgency = "expedited"
    case.deadline_at = utc(case.received_at) + timedelta(hours=URGENCY_HOURS["expedited"])


def _hydrate_extracted_fields(case: Case, extracted: dict) -> None:
    for key, size in (("service_code", 64), ("member_id", 128)):
        field = extracted.get(key)
        if getattr(case, key) or not isinstance(field, dict):
            continue
        value = field.get("value")
        confidence = field.get("confidence")
        if (
            isinstance(value, str) and 0 < len(value) <= size
            and all(char.isalnum() or char in "-_." for char in value)
            and type(confidence) in {int, float} and confidence >= analysis.MIN_FIELD_CONFIDENCE
        ):
            setattr(case, key, value)


def finish_job(db: Session, job_id: str, token: str, result: dict) -> None:
    provider = db.scalar(select(Case.provider_id).join(Job, Job.case_id == Case.id).where(Job.id == job_id))
    if provider:
        content_match.serialize(db, provider)
    case, job = _claimed_rows(db, job_id, token)
    if case is None or job is None:
        return
    if _stale(case, job):
        _release(job, "superseded")
        return
    if not isinstance(result, dict) or result.get("recommendation") not in {"approve", "manual_review"}:
        raise ValueError("invalid_analysis_result")
    json.dumps(result, allow_nan=False)
    extracted = result.get("extracted")
    if isinstance(extracted, dict):
        _shorten_deadline(case, extracted)
        _hydrate_extracted_fields(case, extracted)
    missing = result.get("missing_fields")
    if isinstance(missing, list) and all(isinstance(field, str) for field in missing):
        case.missing_fields = missing
    case.status = "ready" if result["recommendation"] == "approve" and not case.missing_fields else "needs_review"
    db.add(Analysis(case_id=case.id, document_version=job.document_version, result=result))
    if "document_instruction_blocked" in result.get("review_flags", []):
        audit(db, actor_id="analysis-worker", actor_role="system", case_id=case.id,
              action="document_instruction", outcome="denied",
              details={"document_version": job.document_version})
    _release(job, "completed")
    audit(
        db, actor_id="analysis-worker", actor_role="system", action="analysis", case_id=case.id,
        outcome="completed", details={"document_version": job.document_version},
    )
    if isinstance(extracted, dict) and "document_instruction_blocked" not in result.get("review_flags", []):
        reconcile_fax(db, case)


def fail_job(db: Session, job_id: str, token: str) -> None:
    case, job = _claimed_rows(db, job_id, token)
    if case is None or job is None:
        return
    if _stale(case, job):
        _release(job, "superseded")
        return
    job.error_code = "analysis_unavailable"
    if job.attempts >= MAX_ATTEMPTS:
        _release(job, "failed")
    else:
        job.available_at = now() + timedelta(seconds=2 ** job.attempts)
        _release(job, "queued")
    case.status = "needs_review"
    audit(
        db, actor_id="analysis-worker", actor_role="system", action="analysis", case_id=case.id,
        outcome="failed" if job.status == "failed" else "retry_scheduled",
        details={"document_version": job.document_version, "attempt": job.attempts, "code": job.error_code},
    )


def _exhausted_job(db: Session, job_id: str) -> None:
    case_id = db.scalar(select(Job.case_id).where(Job.id == job_id))
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update())
    job = db.get(Job, job_id)
    if case and job and not _stale(case, job):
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
        _release(job, "queued")
        job.available_at = now()
        job.attempts = 0
        job.error_code = None
        audit(
            db, actor_id="analysis-operator", actor_role="system", action="analysis",
            case_id=job.case_id, outcome="requeued", details={"document_version": job.document_version},
        )
    return len(jobs)


def _keep_lease(session_factory, job_id: str, token: str, stop: Event) -> None:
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


def _audit_model_call(session_factory, event: dict, *, job_id: str, case_id: str) -> None:
    # Record only approved metadata from the masked model boundary.
    details = {
        key: value for key, value in event.items()
        if key in {"characters", "input_chars", "page_count", "elapsed_ms", "token_count",
                   "input_tokens", "output_tokens", "total_tokens", "prompt_eval_count", "eval_count",
                   "input_count", "page", "attempt", "success"}
        and type(value) in {int, bool}
    }
    if event.get("stage") in {"generation", "embedding", "reranking"}:
        details["stage"] = event["stage"]
    prompt = event.get("masked_prompt")
    if isinstance(prompt, str) and prompt in MASKED_PROMPT_LABELS:
        details["masked_prompt"] = prompt
    fingerprint = event.get("prompt_fingerprint")
    if isinstance(fingerprint, str) and re.fullmatch("[0-9a-f]{64}", fingerprint):
        details["prompt_fingerprint"] = fingerprint
    details["job_id"] = job_id
    failed = event.get("status") == "unavailable" or event.get("success") is False
    with session_factory.begin() as db:
        audit(
            db, actor_id="analysis-worker", actor_role="system", action="model_call",
            case_id=case_id, outcome="failed" if failed else "recorded",
            details=details,
        )


def process_once(session_factory=SessionLocal, analyzer: Callable[..., dict] | None = None) -> bool:
    with session_factory.begin() as db:
        lease = claim_job(db)
    if lease is None:
        return False
    job_id, token = lease
    if not token:
        with session_factory.begin() as db:
            _exhausted_job(db, job_id)
        return True

    with session_factory.begin() as db:
        pending_input = _snapshot(db, job_id, token)
    if pending_input is None:
        return True
    snapshot, documents = pending_input

    def read_policy_pages(record_id: str) -> list[str]:
        # Editions cannot be edited after publication, even when retired mid-analysis.
        with session_factory() as db:
            return db.scalars(select(PolicyVersion.pages).where(PolicyVersion.id == record_id)).one()

    def read_policy_index(record_id, queries, vectors, **options):
        with session_factory() as db:
            return search_index(db, record_id, queries, vectors, **options)

    def audit_model(event: dict) -> None:
        _audit_model_call(session_factory, event, job_id=job_id, case_id=snapshot["id"])

    stop = Event()
    heartbeat = Thread(target=_keep_lease, args=(session_factory, job_id, token, stop), daemon=True)
    heartbeat.start()
    try:
        if analyzer is None:
            with session_factory() as db:
                catalog = published_policies(db)
            result = analysis.analyze_case(
                case=snapshot, documents=documents, audit=audit_model,
                policies=catalog, read_policy_pages=read_policy_pages, read_policy_index=read_policy_index,
            )
        else:
            result = analyzer(case=snapshot, documents=documents, audit=audit_model)
        with session_factory.begin() as db:
            finish_job(db, job_id, token, result)
    except Exception:
        logger.warning("Analysis failed; job will be retried within its configured limit.")
        with session_factory.begin() as db:
            fail_job(db, job_id, token)
    finally:
        stop.set()
        heartbeat.join(timeout=1)
    return True


def main() -> None:
    from .policy_extraction import process_policy_once

    parser = argparse.ArgumentParser(description="Process PolicyLens clinical analysis jobs.")
    parser.add_argument("--retry-failed", metavar="CASE_ID", nargs="+")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.retry_failed:
        with SessionLocal.begin() as db:
            count = requeue_failed_jobs(db, args.retry_failed)
        logger.info("Requeued %d failed analysis jobs", count)
        return

    interval = float(os.getenv("POLICYLENS_WORKER_POLL_SECONDS", "1"))
    try:
        while True:
            try:
                handled_case = process_once()
                handled_upload = process_policy_once(SessionLocal)
                handled_index = process_index_once(SessionLocal)
                if handled_case or handled_upload or handled_index:
                    continue
            except Exception:
                logger.error("Worker operation failed; database state remains recoverable.")
            time.sleep(interval)
    except KeyboardInterrupt:
        logger.info("Analysis worker stopped.")


if __name__ == "__main__":
    main()
