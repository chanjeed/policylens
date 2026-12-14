"""Deadline-prioritized analysis worker with recoverable PostgreSQL leases."""

import argparse
from collections.abc import Callable
import logging
import os
from threading import Event, Thread
import time

from sqlalchemy import select

from . import analysis
from .db import SessionLocal
from .models import PolicyVersion
from .telemetry import span
from app.services.policies.index import process_index_once, search_index
from app.services.policies.library import published_policies
from .workers.case_analysis import MIN_EXPEDITED_CONFIDENCE, finish_job, snapshot_job
from .workers.leases import LEASE_SECONDS, MAX_ATTEMPTS, claim_job, keep_lease
from .workers.model_audit import MASKED_PROMPT_LABELS, audit_model_call
from .workers.retries import fail_job, mark_exhausted_case, requeue_failed_jobs

__all__ = [
    "LEASE_SECONDS", "MASKED_PROMPT_LABELS", "MAX_ATTEMPTS", "MIN_EXPEDITED_CONFIDENCE",
    "claim_job", "fail_job", "finish_job", "main", "process_once", "requeue_failed_jobs",
]

logger = logging.getLogger(__name__)


def process_once(session_factory=SessionLocal, analyzer: Callable[..., dict] | None = None) -> bool:
    with session_factory.begin() as db:
        lease = claim_job(db)
    if lease is None:
        return False
    job_id, token = lease
    with span("case.analysis") as job:
        return _process_claim(session_factory, analyzer, job_id, token, job)


def _process_claim(session_factory, analyzer, job_id, token, job) -> bool:
    if not token:
        job.fail("analysis_retry_limit")
        with session_factory.begin() as db:
            mark_exhausted_case(db, job_id)
        return True

    with session_factory.begin() as db:
        pending_input = snapshot_job(db, job_id, token)
    if pending_input is None:
        job.set(status="stale")
        return True
    snapshot, documents = pending_input
    job.set(document_count=len(documents))

    def read_policy_pages(record_id: str) -> list[str]:
        # Editions cannot be edited after publication, even when retired mid-analysis.
        with session_factory() as db:
            return db.scalars(select(PolicyVersion.pages).where(PolicyVersion.id == record_id)).one()

    def read_policy_index(record_id, queries, vectors, **options):
        with session_factory() as db:
            return search_index(db, record_id, queries, vectors, **options)

    def audit_model(event: dict) -> None:
        audit_model_call(session_factory, event, job_id=job_id, case_id=snapshot["id"])

    stop = Event()
    heartbeat = Thread(target=keep_lease, args=(session_factory, job_id, token, stop), daemon=True)
    heartbeat.start()
    try:
        with span("case.run"):
            if analyzer is None:
                with session_factory() as db:
                    catalog = published_policies(db)
                result = analysis.analyze_case(
                    case=snapshot, documents=documents, audit=audit_model,
                    policies=catalog, read_policy_pages=read_policy_pages, read_policy_index=read_policy_index,
                )
            else:
                result = analyzer(case=snapshot, documents=documents, audit=audit_model)
        with span("case.save"), session_factory.begin() as db:
            finish_job(db, job_id, token, result)
    except Exception:
        job.fail("analysis_failed")
        logger.warning("Analysis failed; job will be retried within its configured limit.")
        with session_factory.begin() as db:
            fail_job(db, job_id, token)
    finally:
        stop.set()
        heartbeat.join(timeout=1)
    return True


def main() -> None:
    from app.services.policies.extraction import process_policy_once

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
