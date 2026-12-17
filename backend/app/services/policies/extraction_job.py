"""Persistence, progress reporting and model configuration for one policy upload."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlalchemy import select

from app.database.models import PolicyVersion, now
from app.libs.ai.model_client import OllamaClient, openai_demo_enabled
from app.libs.ai.provenance import trusted_policy
from app.libs.ocr import UnreadableDocument, read_pdf
from app.observability.telemetry import Operation, span
from app.services.audit import audit
from app.workers.model_audit import audit_policy_call

EXTRACTION_TIMEOUT_SECONDS = 600
# Reserve time for PDF processing and persistence around both inference attempts.
EXTRACTION_LEASE = timedelta(seconds=2 * EXTRACTION_TIMEOUT_SECONDS, minutes=5)


class Upload(NamedTuple):
    record_id: str
    revision: int
    data: bytes
    started_at: datetime
    source: str | None


def claim_upload(session_factory) -> Upload | None:
    """Only pending uploads and expired leases are eligible for a new attempt."""
    with session_factory.begin() as db:
        row = db.scalar(
            select(PolicyVersion)
            .where((PolicyVersion.status == "pending") |
                   ((PolicyVersion.status == "extracting") & (PolicyVersion.lease_until <= now())))
            .order_by(PolicyVersion.created_at).limit(1).with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        row.status = "extracting"
        started_at = now()
        row.lease_until = started_at + EXTRACTION_LEASE
        db.flush()
        return Upload(row.id, row.revision, row.data, started_at, row.definition.get("source"))


class ExtractionProgress:
    """Include the current batch in each subsequent progress or retry event."""

    def __init__(self, session_factory, upload: Upload):
        self.session_factory = session_factory
        self.upload = upload
        self.batch_details = {}

    def report(self, stage: str) -> None:
        with self.session_factory.begin() as db:
            audit(db, actor_id="analysis-worker", actor_role="system", action="policy_extract_stage",
                  outcome=stage, details={
                      "policy_version_id": self.upload.record_id, "revision": self.upload.revision,
                      **self.batch_details,
                  })

    def start_batch(self, index: int, total: int, timeout: int) -> None:
        self.batch_details.update(
            extraction_batch=index, extraction_batch_count=total, extraction_timeout_seconds=timeout,
        )
        self.report("analyzing")


def read_pages(data: bytes) -> list[str]:
    with span("policy.pdf") as pdf:
        pages = [page.text for page in read_pdf(data)]
        pdf.set(page_count=len(pages), char_count=sum(map(len, pages)))
        if not any(text.strip() for text in pages):
            raise UnreadableDocument("No readable text.")
        return pages


def extraction_client(session_factory, upload: Upload, progress: ExtractionProgress) -> OllamaClient:
    return OllamaClient(
        on_retry=lambda: progress.report("retrying"),
        verified_policy_pdf=openai_demo_enabled() and trusted_policy(upload.data),
        audit=lambda event: audit_policy_call(
            session_factory, event, policy_version_id=upload.record_id, revision=upload.revision,
        ),
    )


def save_draft(
    session_factory, upload: Upload, pages: list[str], suggestions: dict, error: str | None,
) -> None:
    """A readable PDF remains editable even when no suggestions could be generated."""
    with span("policy.save") as save, session_factory.begin() as db:
        row = db.get(PolicyVersion, upload.record_id, with_for_update=True)
        if row is None or row.revision != upload.revision:
            save.set(status="stale")
            return
        row.lease_until = None
        row.pages = pages
        row.error_code = error
        inherited = {}
        if "base_edition_id" in row.definition:
            inherited = {key: row.definition[key] for key in (
                "base_edition_id", "plan_id", "policy_id", "version", "source",
            )}
        row.definition = {**row.definition, **suggestions, **inherited}
        row.status = "draft" if pages else "failed"
        save.set(status=row.status)
        audit(db, actor_id="analysis-worker", actor_role="system", action="policy_extract",
              outcome=error or "completed", details={
                  "policy_version_id": row.id,
                  "duration_seconds": max(1, round((now() - upload.started_at).total_seconds())),
              })


# Compatibility for clients that used the job helpers directly.
_save_draft = save_draft


def process_upload(
    session_factory, upload: Upload, extraction: Operation, *,
    extract_policy: Callable[..., dict], fallback: Callable[[str | None, list[str]], dict],
) -> None:
    from app.workflows.policy_extraction import process_upload as run

    run(session_factory, upload, extraction, extract_policy=extract_policy, fallback=fallback)
