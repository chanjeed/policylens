"""Command line entry point for the analysis worker."""

import argparse
import logging
import os
import time

from app.database.session import SessionLocal
from app.services.policies.index import process_index_once
from app.workers.processor import process_once
from app.workers.retries import requeue_failed_jobs

logger = logging.getLogger(__name__)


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
