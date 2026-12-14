"""PolicyLens review API and synthetic demonstration sessions."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
import os
import re
from textwrap import wrap
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, File, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import case as sql_case, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import copilot_agent, document_requirements, fhir, workflow
from .api_access import Authenticated, Database, deny as _deny, record as _record
from .api_auth import (
    ACCOUNTS, COOKIE_NAME, SESSION_SECONDS, Principal, authenticate, demo_accounts_enabled, end_sessions, start_session,
)
from .api_presenters import (
    FINAL_STATUSES, active_analysis, can_preview_fax, case_detail, case_summary, criteria_projection, redact, utc,
)
from .model_client import AnalysisUnavailable
from .request_draft import compose_draft
from .request_suggestions import request_suggestions
from .fax_fields import render_fax_field
from .ocr import UnreadableDocument
from .api_schemas import (
    AnalysisRetry, ComposeRequest, CopilotRequest, DecisionRequest, InformationRequestInput, IntakeCorrection, PortalRequest,
    DuplicateDecision, Reference, SessionRequest,
)
from .api_tools import ReadTool, policy_summary, run_read_tool, tool_answer
from .policy_api import router as policy_router
from .documents import MAX_DOCUMENT_BYTES
from .models import Analysis, Audit, Case, Document, InformationRequest


app = FastAPI(title="PolicyLens review API")
app.include_router(policy_router)
DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@app.middleware("http")
async def browser_boundary(request: Request, call_next):
    origins = {origin.strip() for origin in os.getenv("POLICYLENS_ALLOWED_ORIGINS", DEFAULT_ORIGINS).split(",")}
    origin = request.headers.get("origin")
    if request.method not in SAFE_METHODS and (
        request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin not in origins)
    ):
        response = JSONResponse({"detail": "cross_origin_request"}, status_code=403)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Cookie"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if response.headers.get("Content-Type", "").startswith("application/pdf"):
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'self'")
    return response


@app.exception_handler(RequestValidationError)
async def _invalid_input(_request: Request, _error: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": "invalid_request"}, status_code=422)


@app.exception_handler(SQLAlchemyError)
async def _database_unavailable(_request: Request, _error: SQLAlchemyError) -> JSONResponse:
    # A DB driver exception can include bound values from a clinical request.
    return JSONResponse({"detail": "database_unavailable"}, status_code=503)


def _identifier(value: str) -> str | None:
    try:
        return str(UUID(value))
    except ValueError:
        return None


def _case(db: Session, principal: Principal, case_id: str, action: str) -> Case:
    if principal.role == "systemadmin":
        _deny(db, principal, action, "permission_required")
    reference = _identifier(case_id)
    item = db.get(Case, reference) if reference else None
    while item and item.merged_into:
        item = db.get(Case, item.merged_into)
    if item is None or (principal.role == "provider" and item.provider_id != principal.provider_id):
        _deny(db, principal, action, "case_not_found", status=404, case_id=reference)
    return item


def _capability(db: Session, principal: Principal, role: str, action: str, case_id: str | None = None) -> None:
    if not principal.permits(role):
        _deny(db, principal, action, "permission_required", case_id=case_id)


def _upload_bytes(file: UploadFile) -> bytes:
    return file.file.read(MAX_DOCUMENT_BYTES + 1)


def _submitter(db: Session, principal: Principal, requested: str | None) -> str:
    _capability(db, principal, "intake", "submit")
    if principal.provider_id and requested and requested != principal.provider_id:
        _deny(db, principal, "submit", "provider_scope_required")
    return principal.provider_id or requested or "provider-demo"


def _profile(principal: Principal) -> dict:
    return {"account": principal.account, "role": principal.role, "capabilities": principal.capabilities}


@app.get("/health", include_in_schema=False)
@app.get("/api/health")
def health(db: Database) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "demo_accounts": demo_accounts_enabled()}


@app.post("/api/session")
def login(body: SessionRequest, request: Request, response: Response, db: Database) -> dict:
    session = start_session(db, body.account)
    if session is None:
        _deny(db, None, "login", "account_unavailable", status=401)
    principal, token = session
    _record(db, principal, "login", "allowed")
    response.set_cookie(
        COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
        secure=request.url.scheme == "https" or os.getenv("POLICYLENS_SECURE_COOKIE") == "1",
    )
    return _profile(principal)


@app.get("/api/session")
def current_session(principal: Authenticated) -> dict:
    return _profile(principal)


@app.delete("/api/session")
def logout(request: Request, response: Response, db: Database) -> dict:
    principal = authenticate(db, request.cookies.get(COOKIE_NAME))
    if principal is not None:
        end_sessions(db, principal.account)
        _record(db, principal, "logout", "allowed")
    response.delete_cookie(COOKIE_NAME)
    return {"signed_out": True}


@app.post("/api/document-requirements")
def required_documents(
    body: document_requirements.ServiceLookup, db: Database, principal: Authenticated,
) -> document_requirements.Checklist:
    """Preview the document list without opening a case or sending data to a model."""
    _capability(db, principal, "intake", "document_requirements")
    result = document_requirements.preview(db, body)
    _record(db, principal, "document_requirements", "allowed", details={"status": result.status})
    return result


@app.post("/api/intakes/json", status_code=202)
def submit_json(body: PortalRequest, db: Database, principal: Authenticated) -> dict:
    provider_id = _submitter(db, principal, body.provider_id or principal.provider_id or body.provider_npi)
    try:
        item = workflow.intake_json(db, provider_id=provider_id, actor_id=principal.account,
                                    actor_role=principal.role, payload=body.payload())
    except workflow.WorkflowError as error:
        _deny(db, principal, "submit", error.code, status=error.status_code)
    db.commit()
    return case_summary(item)


@app.post("/api/fhir/Claim/$submit", responses={200: {"content": {"application/fhir+json": {}}}})
def submit_fhir(body: fhir.RequestBundle, db: Database, principal: Authenticated) -> JSONResponse:
    """Accept a single-service R4 preauthorization and acknowledge receipt only."""
    _capability(db, principal, "intake", "submit")
    try:
        resources = fhir.Resources(body)
        payload = resources.payload(body.identifier)
        sender = _submitter(db, principal, payload["provider_id"])
        item = workflow.intake_json(
            db, provider_id=sender, actor_id=principal.account, actor_role=principal.role,
            payload=payload, channel="fhir",
        )
        receipt = fhir.receipt(item, resources.claim)
    except workflow.WorkflowError as error:
        _deny(db, principal, "submit", error.code, status=error.status_code)
    db.commit()
    return JSONResponse(receipt, media_type="application/fhir+json", headers={"Location": f"/api/cases/{item.id}"})


@app.post("/api/intakes/fax", status_code=202)
def submit_fax(
    db: Database, principal: Authenticated, file: Annotated[UploadFile, File()],
    external_id: Annotated[Reference | None, Form()] = None,
    provider_id: Annotated[Reference | None, Form()] = None,
    urgency: Annotated[Literal["standard", "expedited"], Form()] = "standard",
) -> dict:
    sender = _submitter(db, principal, provider_id)
    try:
        item = workflow.intake_fax(
            db, provider_id=sender, actor_id=principal.account, actor_role=principal.role,
            filename=file.filename or "fax.pdf", data=_upload_bytes(file), external_id=external_id, urgency=urgency,
        )
    except workflow.WorkflowError as error:
        _deny(db, principal, "submit", error.code, status=error.status_code)
    db.commit()
    return case_summary(item)


@app.get("/api/cases")
def cases(db: Database, principal: Authenticated, inbox: bool = False) -> dict:
    if principal.role == "systemadmin":
        _deny(db, principal, "queue_view", "permission_required")
    current_request = ((Case.id == InformationRequest.case_id)
                       & (Case.document_version == InformationRequest.document_version))
    if principal.role == "intake":
        current_request &= InformationRequest.sent_at.is_not(None) | InformationRequest.clinical.is_(False)
    query = select(Case, InformationRequest.due_at, InformationRequest.sent_at).outerjoin(
        InformationRequest, current_request,
    ).where(Case.merged_into.is_(None))
    if principal.provider_id:
        query = query.where(Case.provider_id == principal.provider_id)
    if inbox:
        query = query.where(Case.status == "pended_info" if principal.provider_id else (
            InformationRequest.sent_at.is_(None) & InformationRequest.id.is_not(None)
            & Case.status.not_in(FINAL_STATUSES | {"awaiting_second_review"})
        )).order_by(InformationRequest.due_at, Case.id)
    else:
        query = query.order_by(
            sql_case((Case.status.in_(FINAL_STATUSES), 1), else_=0), Case.deadline_at, Case.received_at, Case.id,
        ).limit(100)
    results = []
    for item, due_at, sent_at in db.execute(query):
        summary = case_summary(item)
        if sent_at and item.status == "pended_info":
            summary["response_due_at"] = utc(due_at)
            if principal.provider_id:
                summary["reason"] = "Respond to the information request."
        elif (due_at and not principal.provider_id
              and item.status not in FINAL_STATUSES | {"awaiting_second_review"}):
            summary["reason"] = "Review the information request draft."
        results.append(summary)
    _record(db, principal, "queue_view", "allowed", details={"case_count": len(results)})
    return {"cases": results}


@app.get("/api/cases/{case_id}")
def case_view(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "case_view")
    result = case_detail(db, item, principal)
    _record(db, principal, "case_view", "allowed", case_id=item.id)
    return result


@app.post("/api/cases/{case_id}/analysis/retry", status_code=202)
def retry_analysis(case_id: str, body: AnalysisRetry, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "analysis_retry")
    _capability(db, principal, "retry_analysis", "analysis_retry", item.id)
    try:
        workflow.retry_analysis(db, case_id=item.id, document_version=body.document_version,
                                actor_id=principal.account, actor_role=principal.role)
    except workflow.WorkflowError as error:
        _deny(db, principal, "analysis_retry", error.code, status=error.status_code, case_id=item.id)
    db.commit()
    return {"analysis_status": "queued", "document_version": body.document_version}


@app.post("/api/cases/{case_id}/information-requests/compose")
def compose_information_request(
    case_id: str, body: ComposeRequest, db: Database, principal: Authenticated,
) -> dict:
    action = "request_preview"
    case = _case(db, principal, case_id, action)
    if principal.role not in {"nurse", "physician"} or not principal.permits("review_documents"):
        _deny(db, principal, action, "permission_required", case_id=case.id)

    def current_selection():
        if case.document_version != body.document_version:
            _deny(db, principal, action, "stale_document_version", status=409, case_id=case.id)
        if case.status not in {"received", "analyzing", "needs_review", "ready", "in_review"}:
            _deny(db, principal, action, "request_not_allowed", status=409, case_id=case.id)
        revision = db.scalar(select(InformationRequest.revision).where(
            InformationRequest.case_id == case.id, InformationRequest.document_version == body.document_version,
        ))
        if (revision or 0) != body.revision:
            _deny(db, principal, action, "stale_request", status=409, case_id=case.id)
        analysis = active_analysis(db, case)
        result = analysis.result if analysis else {}
        items = [item for item in request_suggestions(db, case, result, principal)
                 if item.get("suggestion_id") in body.suggestion_ids]
        if len(items) != len(body.suggestion_ids) or not any(item["kind"] == "clinical" for item in items):
            _deny(db, principal, action, "stale_suggestions", status=409, case_id=case.id)
        return result, items

    result, items = current_selection()
    calls = []
    try:
        preview = compose_draft(db, case, result, items, calls.append)
    except workflow.WorkflowError as error:
        _deny(db, principal, action, error.code, status=error.status_code, case_id=case.id)
    except ValueError:
        _deny(db, principal, action, "draft_too_long", status=422, case_id=case.id)
    # A reviewer may have sent a request or a new analysis may have arrived during inference.
    db.expire_all()
    current_selection()
    message = redact(case, preview["message"])
    if len(message) > 2000:
        _deny(db, principal, action, "draft_too_long", status=422, case_id=case.id)
    _record(db, principal, action, "allowed", case_id=case.id, details={
        "source": preview["source"], "document_version": body.document_version, "revision": body.revision,
        "selection_count": len(items), "model_calls": len(calls),
    })
    return {"message": message, "source": preview["source"]}


@app.post("/api/cases/{case_id}/information-requests")
def information_request(
    case_id: str, body: InformationRequestInput, db: Database, principal: Authenticated,
) -> dict:
    action = "information_request"
    case = _case(db, principal, case_id, action)
    reference = case.id
    if principal.role == "provider":
        _deny(db, principal, action, "permission_required", case_id=reference)
    if not any(account.provider_id == case.provider_id for account in ACCOUNTS.values()):
        _deny(db, principal, action, "provider_inbox_unavailable", status=409, case_id=reference)
    try:
        item = workflow.save_request(
            db, case_id=reference, actor_id=principal.account, actor_role=principal.role,
            message=redact(case, body.message), **body.model_dump(exclude={"message"}),
        )
    except workflow.WorkflowError as error:
        _deny(db, principal, action, error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


@app.post("/api/cases/{case_id}/information-requests/{request_id}/responses", status_code=202)
def information_response(
    case_id: str, request_id: str, db: Database, principal: Authenticated,
    message: Annotated[str, Form(max_length=2000)] = "",
    file: Annotated[UploadFile | None, File()] = None,
) -> dict:
    action = "information_response"
    case = _case(db, principal, case_id, action)
    reference = case.id
    if principal.role != "provider" or not principal.provider_id:
        _deny(db, principal, action, "permission_required", case_id=reference)
    try:
        item = workflow.respond_to_request(
            db, case_id=reference, request_id=_identifier(request_id) or "", provider_id=principal.provider_id,
            actor_id=principal.account, message=redact(case, message.strip()),
            filename=(file.filename if file else None) or "response.pdf", data=_upload_bytes(file) if file else None,
        )
    except workflow.WorkflowError as error:
        _deny(db, principal, action, error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


@app.post("/api/cases/{case_id}/duplicate")
def resolve_duplicate(case_id: str, body: DuplicateDecision, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "duplicate")
    if principal.role != "intake":
        _deny(db, principal, "duplicate", "intake_role_required", case_id=item.id)
    if item.id != _identifier(case_id):
        _deny(db, principal, "duplicate", "case_merged", status=409, case_id=item.id)
    try:
        item = workflow.resolve_duplicate(db, item, body.candidate_id, body.decision, principal.account)
    except workflow.WorkflowError as error:
        _deny(db, principal, "duplicate", error.code, status=error.status_code, case_id=case_id)
    db.commit()
    return case_detail(db, item, principal)


@app.patch("/api/cases/{case_id}/intake-fields")
def correct_intake(case_id: str, body: IntakeCorrection, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "intake_correction")
    reference = item.id
    if principal.role != "intake":
        _deny(db, principal, "intake_correction", "intake_role_required", case_id=reference)
    fields = body.model_dump(exclude_unset=True, exclude_none=True)
    if not fields:
        _deny(db, principal, "intake_correction", "no_intake_corrections", status=422, case_id=reference)
    try:
        item = workflow.correct_intake(db, case_id=reference, actor_id=principal.account, corrections=fields)
    except workflow.WorkflowError as error:
        _deny(db, principal, "intake_correction", error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


@app.get("/api/cases/{case_id}/identifiers")
def case_identifiers(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "unmask")
    _capability(db, principal, "unmask", "unmask", item.id)
    _record(db, principal, "unmask", "allowed", case_id=item.id)
    return {"member_id": item.member_id, "provider_id": item.provider_id}


@app.post("/api/cases/{case_id}/documents", status_code=202)
def upload_document(case_id: str, db: Database, principal: Authenticated, file: Annotated[UploadFile, File()]) -> dict:
    item = _case(db, principal, case_id, "document_upload")
    _capability(db, principal, "upload", "document_upload", item.id)
    reference = item.id
    try:
        document = workflow.add_document(
            db, case_id=reference, actor_id=principal.account, actor_role=principal.role,
            filename=file.filename or "clinical-document.pdf", data=_upload_bytes(file),
        )
    except workflow.WorkflowError as error:
        _deny(db, principal, "document_upload", error.code, status=error.status_code, case_id=reference)
    db.commit()
    return {"id": document.id, "document_version": document.version}


def _masked_pdf(item: Case, result: dict, document_id: str) -> bytes | None:
    pages = {page["page"]: page["text"] for page in result.get("pages", [])
             if page.get("document_id") == document_id and type(page.get("page")) is int
             and 0 < page["page"] <= 200 and isinstance(page.get("text"), str)}
    if not pages:
        return None
    output = BytesIO()
    canvas = Canvas(output, pagesize=(612, 792), pageCompression=1)
    canvas.setTitle("PolicyLens redacted clinical evidence")
    for number in range(1, max(pages) + 1):
        canvas.setFont("Helvetica-Bold", 12)
        canvas.drawString(40, 752, f"Redacted clinical evidence | Source page {number}")
        content = redact(item, pages[number]) if number in pages else "No validated text available on this page."
        lines = [line for paragraph in content.splitlines() for line in wrap(paragraph, width=95)]
        text_object = canvas.beginText(40, 725)
        text_object.setFont("Helvetica", 9)
        text_object.setLeading(11)
        for line in lines[:58]:
            text_object.textLine(line)
        if len(lines) > 58:
            text_object.textLine("[View the cited evidence in the review screen.]")
        canvas.drawText(text_object)
        canvas.showPage()
    canvas.save()
    return output.getvalue()


@app.get("/api/cases/{case_id}/documents/{document_id}")
def read_document(case_id: str, document_id: str, db: Database, principal: Authenticated) -> Response:
    item = _case(db, principal, case_id, "document_view")
    _capability(db, principal, "review_documents", "document_view", item.id)
    reference = item.id
    doc_id = _identifier(document_id)
    row = db.scalar(select(Document.id).where(Document.id == doc_id, Document.case_id == reference))
    if not row:
        _deny(db, principal, "document_view", "document_not_found", status=404, case_id=reference)
    analysis = active_analysis(db, item)
    data = _masked_pdf(item, analysis.result, row) if analysis else None
    if not data:
        _deny(db, principal, "document_view", "masked_document_unavailable", status=409, case_id=reference)
    _record(db, principal, "masked_document_view", "allowed", case_id=reference, details={"document_id": row})
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="clinical.pdf"'})


@app.get("/api/cases/{case_id}/documents/{document_id}/fax-fields/{field}")
def fax_field(case_id: str, document_id: str, field: str, db: Database, principal: Authenticated) -> Response:
    action = "intake_fax_field"
    item = _case(db, principal, case_id, action)
    if not can_preview_fax(principal, item) or field not in {"service_code", "diagnosis_codes", "urgency"}:
        _deny(db, principal, action, "permission_required", case_id=item.id)
    doc = db.execute(select(Document.id, Document.data).where(
        Document.case_id == item.id, Document.id == _identifier(document_id), Document.kind == "fax",
        Document.version <= item.document_version,
    )).one_or_none()
    if doc is None:
        _deny(db, principal, action, "document_not_found", status=404, case_id=item.id)
    analysis = active_analysis(db, item)
    entry = analysis.result.get("extracted", {}).get(field) if analysis else None
    if not isinstance(entry, dict):
        _deny(db, principal, action, "fax_field_unavailable", status=422, case_id=item.id)
    source = re.fullmatch(r"ocr page ([1-9][0-9]{0,2})", str(entry.get("source")))
    origin = entry.get("document_id")
    if origin is None:
        # Older analyses have a page number only. Never infer a source across files.
        if db.scalar(select(Document.id).where(Document.case_id == item.id, Document.id != doc.id).limit(1)) is None:
            origin = doc.id
    value = entry.get("value")
    if field == "diagnosis_codes":
        value = value[0] if isinstance(value, list) and len(value) == 1 else None
    if not source or origin != doc.id or not isinstance(value, str) or not value:
        _deny(db, principal, action, "fax_field_unavailable", status=422, case_id=item.id)
    page = int(source[1])
    version = item.document_version
    # Rendering is CPU-bound. Release the read transaction before invoking OCR.
    db.commit()
    try:
        image = render_fax_field(doc.data, page, field, value)
    except UnreadableDocument:
        _deny(db, principal, action, "fax_field_unavailable", status=422, case_id=item.id)
    except AnalysisUnavailable:
        _deny(db, principal, action, "fax_preview_unavailable", status=503, case_id=item.id)
    db.refresh(item)
    if item.document_version != version or not can_preview_fax(principal, item):
        _deny(db, principal, action, "fax_field_unavailable", status=409, case_id=item.id)
    _record(db, principal, action, "allowed", case_id=item.id,
            details={"document_id": doc.id, "field": field, "page": page})
    return Response(image, media_type="image/png", headers={"Cross-Origin-Resource-Policy": "same-origin"})


@app.get("/api/cases/{case_id}/documents/{document_id}/original")
def download_original(case_id: str, document_id: str, db: Database, principal: Authenticated) -> Response:
    item = _case(db, principal, case_id, "unmasked_document_view")
    _capability(db, principal, "unmask", "unmasked_document_view", item.id)
    doc_id = _identifier(document_id)
    data = db.scalar(select(Document.data).where(Document.id == doc_id, Document.case_id == item.id))
    if not data:
        _deny(db, principal, "unmasked_document_view", "document_not_found", status=404, case_id=item.id)
    _record(db, principal, "unmasked_document_view", "allowed", case_id=item.id, details={"document_id": doc_id})
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": 'attachment; filename="clinical-original.pdf"',
        "Content-Security-Policy": "sandbox",
    })


@app.get("/api/cases/{case_id}/criteria")
def case_criteria(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "criteria_view")
    _capability(db, principal, "review_documents", "criteria_view", item.id)
    analysis = active_analysis(db, item)
    result = analysis.result if analysis else {}
    _record(db, principal, "criteria_view", "allowed", case_id=item.id)
    return {"criteria": criteria_projection(item, result), "policy": policy_summary(result)}


@app.get("/api/cases/{case_id}/tools/{tool}")
def read_tool(case_id: str, tool: ReadTool, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "copilot_tool")
    _capability(db, principal, "copilot", "copilot_tool", item.id)
    result = run_read_tool(db, item, tool, principal)
    _record(db, principal, "copilot_tool", "allowed", case_id=item.id, details={"tool": tool})
    return {"tool": tool, "result": result}


@app.get("/api/cases/{case_id}/audit")
def case_audit(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "audit_view")
    _capability(db, principal, "review_documents", "audit_view", item.id)
    events = db.scalars(select(Audit).where(Audit.case_id == item.id).order_by(
        Audit.created_at.desc(), Audit.id,
    ).limit(100))
    result = [{"event": e.action, "at": utc(e.created_at), "account": e.actor_id,
               "role": e.actor_role, "outcome": e.outcome} for e in events]
    _record(db, principal, "audit_view", "allowed", case_id=item.id)
    return {"events": result}


@app.post("/api/cases/{case_id}/decisions")
def decide(case_id: str, body: DecisionRequest, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "decision")
    _capability(db, principal, "decide", "decision", item.id)
    reference = item.id
    reason = redact(item, body.reason) if body.reason else None
    try:
        workflow.decide(db, case_id=reference, reviewer_id=principal.account, reviewer_role=principal.role,
                        outcome=body.outcome, reason=reason, document_version=body.document_version)
    except workflow.WorkflowError as error:
        _deny(db, principal, "decision", error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


_RISK_INTENT = re.compile(r"deadline|time limit|time remaining|\b72\b|expedit|期限|迅速|滞留|残り時間", re.I)
_EVIDENCE_INTENT = re.compile(
    r"mri|policy|evidence|document|criteri|coverage|missing|support|requirements|腰椎|基準|方針|根拠|不足|資料", re.I,
)
_TOOL_INTENTS: tuple[tuple[ReadTool, re.Pattern[str]], ...] = (
    ("eligibility", re.compile(r"eligib|適格|加入資格", re.I)),
    ("history", re.compile(r"history|prior submissions|履歴", re.I)),
    ("code", re.compile(r"service code|procedure code|サービスコード|手技コード", re.I)),
)
_FOLLOW_UP = re.compile(r"^(?:why|why is that|please explain|なぜ|詳しく|理由は)\s*[?？。.]?$", re.I)
_CASE_INFO = re.compile(
    r"what(?:'s| is) this (?:case|request) about|summari[sz]e (?:this |the )?(?:case|request)|"
    r"case (?:overview|summary|details|status|information|id)|status of (?:this |the )?(?:case|request)|"
    r"requested service|service (?:is |was )?requested|diagnosis codes?|(?:plan|member|provider) id|"
    r"^(?:what is |what's )?(?:the )?(?:decision )?deadline[?.! ]*$|case deadline|"
    r"(?:this case|this request).{0,12}(?:status|urgency)|when was (?:it|this) submitted|"
    r"how many (?:supporting |attached )?(?:pdfs?|documents?|attachments?)|submission channel|"
    r"when (?:is|was) (?:this |the )?(?:case|request) (?:due|received|submitted)|"
    r"(?:this case|this request).{0,15}(?:deadline|expedited)|deadline (?:for|of) this (?:case|request)|"
    r"(?:案件|申請)(?:の)?(?:概要|詳細|情報|内容|状況|ステータス|を要約)|この(?:案件|申請).{0,8}(?:期限|緊急度|いつ)|"
    r"診断コード|プランID|添付(?:資料|書類|PDF)の数|受付日時|申請経路", re.I,
)
_HISTORY_INTENTS = {"case_info", "case_evidence", "expedited_risk", "unsupported_question", "eligibility", "history", "code"}


def _due_answer(db: Session) -> str:
    current = datetime.now(UTC)
    recommendation = Analysis.result["recommendation"].as_string()
    cases_at_risk = db.execute(select(Case, recommendation).outerjoin(
        Analysis, (Analysis.case_id == Case.id) & (Analysis.document_version == Case.document_version),
    ).where(
        Case.urgency == "expedited", Case.status.notin_(FINAL_STATUSES), Case.merged_into.is_(None),
        Case.deadline_at <= current + timedelta(hours=24),
    ).order_by(Case.deadline_at, Case.id).limit(25))
    rows = []
    for case, case_recommendation in cases_at_risk:
        remaining = int((utc(case.deadline_at) - current).total_seconds() / 60)
        remaining_text = f"{remaining} minutes remaining" if remaining >= 0 else f"{abs(remaining)} minutes overdue"
        case_data = case_summary(case, result={"recommendation": case_recommendation})
        rows.append(f"- {case_data['id']}: {remaining_text}. {case_data['reason']}")
    return ("Expedited cases due within 24 hours or overdue:\n" + "\n".join(rows)
            if rows else "No expedited cases are due within 24 hours or overdue.")


def _evidence_answer(item: Case, analysis: Analysis | None) -> tuple[str, list[dict]]:
    if analysis is None:
        return "An analysis for the current document version is unavailable. A reviewer must verify the evidence.", []
    result = analysis.result
    criteria = criteria_projection(item, result)
    pending = [criterion for criterion in criteria if criterion["status"] != "met"]
    if not criteria:
        return "A reviewer must confirm the applicable policy and evidence before making a decision.", []
    selected = pending or criteria
    citations = [criterion["citation"] for criterion in selected if criterion["citation"]]
    policy = policy_summary(result) or {}
    heading = f"Policy {policy['id']} (version {policy['version']}). " if policy.get("id") and policy.get("version") else ""
    status = ("Evidence is missing, unclear, or does not satisfy one or more criteria." if pending
              else "The published criteria have been matched with evidence. A reviewer must confirm the decision.")
    lines = []
    for criterion in selected:
        citation = criterion["citation"]
        source = f" (source page {citation['page']})" if citation else " (no verified citation)"
        lines.append(f"- {criterion['description']}: {criterion['status']}{source}")
        if criterion["status"] != "met" and criterion["required_documents"]:
            lines.append("  Documentation to verify: " + ", ".join(criterion["required_documents"]))
    return heading + status + "\n" + "\n".join(lines), citations


def _copilot_events(db: Session, item: Case, principal: Principal):
    return db.scalars(select(Audit).where(
        Audit.case_id == item.id,
        Audit.actor_id == principal.account,
        Audit.action == "copilot",
    ).order_by(Audit.created_at.desc(), Audit.id).limit(20))


@app.get("/api/cases/{case_id}/copilot")
def copilot_history(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "copilot")
    _capability(db, principal, "copilot", "copilot", item.id)
    turns = [
        {"intent": event.details["intent"], "at": utc(event.created_at),
         "document_version": event.details.get("document_version")}
        for event in _copilot_events(db, item, principal)
        if event.details.get("intent") in _HISTORY_INTENTS
    ]
    _record(db, principal, "copilot_history", "allowed", case_id=item.id)
    return {"turns": turns}


@app.post("/api/cases/{case_id}/copilot")
def copilot(case_id: str, body: CopilotRequest, request: Request, db: Database, principal: Authenticated) -> dict:
    item = _case(db, principal, case_id, "copilot")
    _capability(db, principal, "copilot", "copilot", item.id)
    question = redact(item, body.question)
    tool = next((label for label, pattern in _TOOL_INTENTS if pattern.search(question)), None)
    previous_intent = None
    if _FOLLOW_UP.fullmatch(question):
        previous_intent = next((
            event.details.get("intent")
            for event in _copilot_events(db, item, principal)
            if event.details.get("document_version") == item.document_version
            and event.details.get("intent") in {"case_evidence", "expedited_risk"}
        ), None)
    version = item.document_version
    # End the read snapshot before local inference. Queue polling writes its own audit.
    db.commit()
    metrics = {}
    try:
        intent, answer, citations = copilot_agent.run(
            db, item, principal, question, previous_intent, _due_answer, _evidence_answer, metrics,
        )
        mode = "agent"
    except AnalysisUnavailable:
        intent, answer, citations = _fallback(db, item, principal, question, previous_intent, tool)
        mode = "fallback"
    db.commit()
    if authenticate(db, request.cookies.get(COOKIE_NAME)) != principal:
        _deny(db, principal, "copilot", "session_required", status=401, case_id=item.id)
    db.refresh(item)
    if item.document_version != version or item.merged_into:
        _deny(db, principal, "copilot", "case_changed", status=409, case_id=item.id)
    _record(db, principal, "copilot", "allowed", case_id=item.id, details={
        "intent": intent, "document_version": item.document_version, "citation_count": len(citations),
        "mode": mode, **metrics,
    })
    return {"answer": answer, "citations": citations, "mode": mode}


def _fallback(db, item, principal, question, previous_intent, tool):
    citations: list[dict] = []
    if _CASE_INFO.search(question):
        tool = "case_info"
    if tool != "case_info" and (previous_intent == "expedited_risk" or _RISK_INTENT.search(question)):
        intent = "expedited_risk"
        answer = _due_answer(db)
    elif tool is not None:
        intent = tool
        answer = tool_answer(tool, run_read_tool(db, item, tool, principal))
    elif previous_intent == "case_evidence" or _EVIDENCE_INTENT.search(question):
        intent = "case_evidence"
        answer, citations = _evidence_answer(item, active_analysis(db, item))
    else:
        intent = "unsupported_question"
        answer = "Ask about this case's policy evidence or expedited deadline risk."
    return intent, answer, citations
