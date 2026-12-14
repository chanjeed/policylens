"""Case attachments and missing intake fields."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.constants import FINAL_STATUSES
from ...core.errors import WorkflowError
from app.services.documents.validation import document_identity, safe_filename
from app.database.models import Case, Document
from ..audit import audit
from .analysis_jobs import queue_analysis
from .common import locked_case, require_no_pending_request


def validate_document(data: bytes) -> str:
    try:
        return document_identity(data)
    except ValueError as error:
        raise WorkflowError(422, str(error)) from error


def store_document(
    db: Session, case: Case, filename: str, content: bytes, digest: str, *, kind: str = "attachment",
) -> Document:
    document = Document(
        case_id=case.id, filename=safe_filename(filename), data=content,
        kind=kind, sha256=digest, version=case.document_version,
    )
    db.add(document)
    return document


def refresh_missing_fields(db: Session, case: Case) -> None:
    has_document = db.scalar(select(Document.id).where(Document.case_id == case.id).limit(1))
    missing = [
        field for field, value in (
            ("member_id", case.member_id), ("service_code", case.service_code),
            ("diagnosis_codes", case.extracted.get("diagnosis_codes")), ("attachments", has_document),
        ) if not value
    ]
    case.missing_fields = missing


def add_document(
    db: Session, *, case_id: str, actor_id: str, filename: str, data: bytes,
    actor_role: str = "intake",
) -> Document:
    digest = validate_document(data)
    case = locked_case(db, case_id)
    require_no_pending_request(case)
    duplicate = db.scalar(select(Document).where(Document.case_id == case.id, Document.sha256 == digest))
    if duplicate:
        return duplicate
    if case.status in FINAL_STATUSES:
        raise WorkflowError(409, "case_already_decided")
    case.document_version += 1
    if actor_role in {"intake", "intake_coordinator", "provider"}:
        case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
    document = store_document(db, case, filename, data, digest)
    refresh_missing_fields(db, case)
    queue_analysis(db, case)
    db.flush()
    audit(
        db, actor_id=actor_id, actor_role=actor_role, action="add_document", case_id=case.id,
        outcome="received", details={"document_id": document.id, "version": case.document_version},
    )
    return document
