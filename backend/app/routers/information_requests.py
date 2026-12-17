"""Information request previews, submissions, and responses."""

from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from sqlalchemy import select

from app.core.errors import WorkflowError
from app.services.information_requests.commands import respond_to_request, save_request
from app.dependencies.access import Authenticated, Database, deny, record
from app.services.auth import active_users
from ..presenters import active_analysis, case_detail, redact
from app.schemas import ComposeRequest, InformationRequestInput
from app.database.models import InformationRequest
from app.services.information_requests.draft import compose_draft
from app.services.information_requests.suggestions import request_suggestions
from .shared import parse_identifier, require_case, upload_bytes


router = APIRouter(prefix="/api/cases/{case_id}/information-requests")


@router.post("/compose")
def compose_information_request(
    case_id: str, body: ComposeRequest, db: Database, principal: Authenticated,
) -> dict:
    action = "request_preview"
    case = require_case(db, principal, case_id, action)
    if principal.role not in {"nurse", "physician"} or not principal.permits("review_documents"):
        deny(db, principal, action, "permission_required", case_id=case.id)

    def current_selection():
        if case.document_version != body.document_version:
            deny(db, principal, action, "stale_document_version", status=409, case_id=case.id)
        if case.status not in {"received", "analyzing", "needs_review", "ready", "in_review"}:
            deny(db, principal, action, "request_not_allowed", status=409, case_id=case.id)
        revision = db.scalar(select(InformationRequest.revision).where(
            InformationRequest.case_id == case.id, InformationRequest.document_version == body.document_version,
        ))
        if (revision or 0) != body.revision:
            deny(db, principal, action, "stale_request", status=409, case_id=case.id)
        analysis = active_analysis(db, case)
        result = analysis.result if analysis else {}
        items = [item for item in request_suggestions(db, case, result, principal)
                 if item.get("suggestion_id") in body.suggestion_ids]
        if len(items) != len(body.suggestion_ids) or not any(item["kind"] == "clinical" for item in items):
            deny(db, principal, action, "stale_suggestions", status=409, case_id=case.id)
        return result, items

    result, items = current_selection()
    calls = []
    try:
        preview = compose_draft(db, case, result, items, calls.append)
    except WorkflowError as error:
        deny(db, principal, action, error.code, status=error.status_code, case_id=case.id)
    except ValueError:
        deny(db, principal, action, "draft_too_long", status=422, case_id=case.id)
    # A reviewer may have sent a request or a new analysis may have arrived during inference.
    db.expire_all()
    current_selection()
    message = redact(case, preview["message"])
    if len(message) > 2000:
        deny(db, principal, action, "draft_too_long", status=422, case_id=case.id)
    record(db, principal, action, "allowed", case_id=case.id, details={
        "source": preview["source"], "document_version": body.document_version, "revision": body.revision,
        "selection_count": len(items), "model_calls": len(calls),
    })
    return {"message": message, "source": preview["source"]}


@router.post("")
def information_request(
    case_id: str, body: InformationRequestInput, db: Database, principal: Authenticated,
) -> dict:
    action = "information_request"
    case = require_case(db, principal, case_id, action)
    reference = case.id
    if principal.role == "provider":
        deny(db, principal, action, "permission_required", case_id=reference)
    if not any(account.role == "provider" and account.provider_id == case.provider_id for account in active_users(db)):
        deny(db, principal, action, "provider_inbox_unavailable", status=409, case_id=reference)
    try:
        item = save_request(
            db, case_id=reference, actor_id=principal.account, actor_role=principal.role,
            message=redact(case, body.message), **body.model_dump(exclude={"message"}),
        )
    except WorkflowError as error:
        deny(db, principal, action, error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


@router.post("/{request_id}/responses", status_code=202)
def information_response(
    case_id: str, request_id: str, db: Database, principal: Authenticated,
    message: Annotated[str, Form(max_length=2000)] = "",
    file: Annotated[UploadFile | None, File()] = None,
) -> dict:
    action = "information_response"
    case = require_case(db, principal, case_id, action)
    reference = case.id
    if principal.role != "provider" or not principal.provider_id:
        deny(db, principal, action, "permission_required", case_id=reference)
    try:
        item = respond_to_request(
            db, case_id=reference, request_id=parse_identifier(request_id) or "", provider_id=principal.provider_id,
            actor_id=principal.account, message=redact(case, message.strip()),
            filename=(file.filename if file else None) or "response.pdf", data=upload_bytes(file) if file else None,
        )
    except WorkflowError as error:
        deny(db, principal, action, error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)
