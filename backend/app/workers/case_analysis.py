"""Snapshot a case for analysis and persist the result for that document version."""

from datetime import timedelta
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.analysis.review import MIN_EXPEDITED_CONFIDENCE, MIN_FIELD_CONFIDENCE
from app.services.cases import content_match
from app.database.models import Analysis, Case, Document, Job, PolicyVersion
from app.core.constants import URGENCY_HOURS
from app.core.time import utc
from app.services.audit import audit
from app.services.cases.duplicates import reconcile_fax
from .leases import claimed_rows, is_stale, release


def snapshot_job(db: Session, job_id: str, token: str) -> tuple[dict, list[dict]] | None:
    case, job = claimed_rows(db, job_id, token)
    if case is None or job is None:
        return None
    if is_stale(case, job):
        release(job, "superseded")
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
    for key, size in (("service_code", 64), ("member_id", 128), ("plan_id", 64)):
        field = extracted.get(key)
        if getattr(case, key) or not isinstance(field, dict):
            continue
        value = field.get("value")
        confidence = field.get("confidence")
        if (
            isinstance(value, str) and 0 < len(value) <= size
            and all(char.isalnum() or char in "-_." for char in value)
            and type(confidence) in {int, float} and confidence >= MIN_FIELD_CONFIDENCE
        ):
            setattr(case, key, value)


def finish_job(db: Session, job_id: str, token: str, result: dict) -> None:
    provider = db.scalar(select(Case.provider_id).join(Job, Job.case_id == Case.id).where(Job.id == job_id))
    if provider:
        content_match.serialize(db, provider)
    case, job = claimed_rows(db, job_id, token)
    if case is None or job is None:
        return
    if is_stale(case, job):
        release(job, "superseded")
        return
    if not isinstance(result, dict) or result.get("recommendation") not in {"approve", "manual_review"}:
        raise ValueError("invalid_analysis_result")
    json.dumps(result, allow_nan=False)
    # Serialize with edition deletion. Retry with a fresh catalog if deletion won.
    path = (result.get("policy") or {}).get("path")
    if isinstance(path, str) and path.startswith("library/"):
        edition = select(PolicyVersion.id).where(PolicyVersion.id == path.removeprefix("library/"))
        if db.scalar(edition.with_for_update(read=True)) is None:
            raise ValueError("policy_edition_deleted")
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
    release(job, "completed")
    audit(
        db, actor_id="analysis-worker", actor_role="system", action="analysis", case_id=case.id,
        outcome="completed", details={"document_version": job.document_version},
    )
    if isinstance(extracted, dict) and "document_instruction_blocked" not in result.get("review_flags", []):
        reconcile_fax(db, case)
