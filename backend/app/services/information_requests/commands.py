"""Draft, issue and answer requests for additional information."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import WorkflowError
from ...core.time import utc
from app.database.models import Case, Document, InformationRequest, now
from ..audit import audit
from ..cases.analysis_jobs import queue_analysis
from ..cases.common import locked_case
from ..cases.documents import refresh_missing_fields, store_document, validate_document


def save_request(
    db: Session, *, case_id: str, actor_id: str, actor_role: str, message: str,
    due_at: datetime, requires_pdf: bool, document_version: int, revision: int, action: str,
    confirmed: bool = False,
) -> Case:
    clinical = actor_role in {"nurse", "physician"}
    if action not in {"save", "send"} or not (clinical or (action == "save" and actor_role == "intake")):
        raise WorkflowError(403, "permission_required")
    if action == "send" and confirmed is not True:
        raise WorkflowError(422, "review_required")
    case = locked_case(db, case_id)
    if case.status not in {"received", "analyzing", "needs_review", "ready", "in_review"}:
        raise WorkflowError(409, "request_not_allowed")
    if case.document_version != document_version:
        raise WorkflowError(409, "stale_document_version")
    instant = now()
    if not instant < due_at <= utc(case.deadline_at):
        raise WorkflowError(422, "invalid_response_deadline")
    request = db.scalar(select(InformationRequest).where(
        InformationRequest.case_id == case.id, InformationRequest.document_version == document_version,
    ))
    if request and request.clinical and not clinical:
        raise WorkflowError(403, "permission_required")
    if revision != (request.revision if request else 0) or (request and request.sent_at):
        raise WorkflowError(409, "stale_request")
    if request is None:
        request = InformationRequest(case_id=case.id, document_version=document_version)
        db.add(request)
    request.clinical = clinical
    request.message = message
    request.requires_pdf = requires_pdf
    request.due_at = utc(due_at)
    if action == "send":
        request.sent_by = actor_id
        request.sent_at = instant
        case.status = "pended_info"
    db.flush()
    audit(db, actor_id=actor_id, actor_role=actor_role, case_id=case.id,
          action="information_request", outcome="sent" if action == "send" else "saved",
          details={"request_id": request.id, "version": document_version, "revision": request.revision,
                   "confirmed": action == "send" and confirmed})
    return case


def respond_to_request(
    db: Session, *, case_id: str, request_id: str, provider_id: str, actor_id: str,
    message: str, filename: str, data: bytes | None,
) -> Case:
    case = locked_case(db, case_id)
    if case.provider_id != provider_id:
        raise WorkflowError(404, "case_not_found")
    request = db.scalar(select(InformationRequest).where(
        InformationRequest.case_id == case.id, InformationRequest.id == request_id,
        InformationRequest.sent_at.is_not(None),
    ))
    if request is None:
        raise WorkflowError(404, "request_not_found")
    if (case.status != "pended_info" or request.answered_at is not None
            or request.document_version != case.document_version):
        raise WorkflowError(409, "stale_request")
    if data is None and (request.requires_pdf or not message):
        raise WorkflowError(422, "response_pdf_required" if request.requires_pdf else "empty_response")
    if data is not None:
        digest = validate_document(data)
        if db.scalar(select(Document.id).where(Document.case_id == case.id, Document.sha256 == digest)):
            raise WorkflowError(409, "duplicate_response_pdf")
    # A reply is a new evidence version even when it contains only a note for the reviewer.
    case.document_version += 1
    if data is not None:
        document = store_document(db, case, filename, data, digest)
        db.flush()
        request.document_id = document.id
    request.response = message or None
    request.answered_at = now()
    case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
    refresh_missing_fields(db, case)
    queue_analysis(db, case)
    db.flush()
    audit(db, actor_id=actor_id, actor_role="provider", case_id=case.id,
          action="information_response", outcome="received",
          details={"request_id": request.id, "version": case.document_version, "document_id": request.document_id})
    return case
