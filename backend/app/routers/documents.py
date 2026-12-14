"""Case documents, masked previews, and fax fields."""

from io import BytesIO
import re
from textwrap import wrap
from typing import Annotated

from fastapi import APIRouter, File, Response, UploadFile
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select

from app.core.errors import WorkflowError
from app.services.cases.documents import add_document
from app.dependencies.access import Authenticated, Database, deny, record
from ..presenters import active_analysis, can_preview_fax, redact
from app.services.documents.fax_fields import render_fax_field
from app.libs.ai.model_client import AnalysisUnavailable
from app.database.models import Case, Document
from app.libs.ocr import UnreadableDocument
from .shared import parse_identifier, require_capability, require_case, upload_bytes


router = APIRouter(prefix="/api/cases/{case_id}/documents")


@router.post("", status_code=202)
def upload_document(case_id: str, db: Database, principal: Authenticated, file: Annotated[UploadFile, File()]) -> dict:
    item = require_case(db, principal, case_id, "document_upload")
    require_capability(db, principal, "upload", "document_upload", item.id)
    reference = item.id
    try:
        document = add_document(
            db, case_id=reference, actor_id=principal.account, actor_role=principal.role,
            filename=file.filename or "clinical-document.pdf", data=upload_bytes(file),
        )
    except WorkflowError as error:
        deny(db, principal, "document_upload", error.code, status=error.status_code, case_id=reference)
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
        content = (redact(item, pages[number], review_text=True) if number in pages
                   else "No validated text available on this page.")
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


@router.get("/{document_id}")
def read_document(case_id: str, document_id: str, db: Database, principal: Authenticated) -> Response:
    item = require_case(db, principal, case_id, "document_view")
    require_capability(db, principal, "review_documents", "document_view", item.id)
    reference = item.id
    doc_id = parse_identifier(document_id)
    row = db.scalar(select(Document.id).where(Document.id == doc_id, Document.case_id == reference))
    if not row:
        deny(db, principal, "document_view", "document_not_found", status=404, case_id=reference)
    analysis = active_analysis(db, item)
    data = _masked_pdf(item, analysis.result, row) if analysis else None
    if not data:
        deny(db, principal, "document_view", "masked_document_unavailable", status=409, case_id=reference)
    record(db, principal, "masked_document_view", "allowed", case_id=reference, details={"document_id": row})
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="clinical.pdf"'})


@router.get("/{document_id}/fax-fields/{field}")
def fax_field(case_id: str, document_id: str, field: str, db: Database, principal: Authenticated) -> Response:
    action = "intake_fax_field"
    item = require_case(db, principal, case_id, action)
    if not can_preview_fax(principal, item) or field not in {"service_code", "diagnosis_codes", "urgency"}:
        deny(db, principal, action, "permission_required", case_id=item.id)
    doc = db.execute(select(Document.id, Document.data).where(
        Document.case_id == item.id, Document.id == parse_identifier(document_id), Document.kind == "fax",
        Document.version <= item.document_version,
    )).one_or_none()
    if doc is None:
        deny(db, principal, action, "document_not_found", status=404, case_id=item.id)
    analysis = active_analysis(db, item)
    entry = analysis.result.get("extracted", {}).get(field) if analysis else None
    if not isinstance(entry, dict):
        deny(db, principal, action, "fax_field_unavailable", status=422, case_id=item.id)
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
        deny(db, principal, action, "fax_field_unavailable", status=422, case_id=item.id)
    page = int(source[1])
    version = item.document_version
    # Rendering is CPU-bound. Release the read transaction before invoking OCR.
    db.commit()
    try:
        image = render_fax_field(doc.data, page, field, value)
    except UnreadableDocument:
        deny(db, principal, action, "fax_field_unavailable", status=422, case_id=item.id)
    except AnalysisUnavailable:
        deny(db, principal, action, "fax_preview_unavailable", status=503, case_id=item.id)
    db.refresh(item)
    if item.document_version != version or not can_preview_fax(principal, item):
        deny(db, principal, action, "fax_field_unavailable", status=409, case_id=item.id)
    record(db, principal, action, "allowed", case_id=item.id,
            details={"document_id": doc.id, "field": field, "page": page})
    return Response(image, media_type="image/png", headers={"Cross-Origin-Resource-Policy": "same-origin"})


@router.get("/{document_id}/original")
def download_original(case_id: str, document_id: str, db: Database, principal: Authenticated) -> Response:
    item = require_case(db, principal, case_id, "unmasked_document_view")
    require_capability(db, principal, "unmask", "unmasked_document_view", item.id)
    doc_id = parse_identifier(document_id)
    data = db.scalar(select(Document.data).where(Document.id == doc_id, Document.case_id == item.id))
    if not data:
        deny(db, principal, "unmasked_document_view", "document_not_found", status=404, case_id=item.id)
    record(db, principal, "unmasked_document_view", "allowed", case_id=item.id, details={"document_id": doc_id})
    return Response(data, media_type="application/octet-stream", headers={
        "Content-Disposition": 'attachment; filename="clinical-original.pdf"',
        "Content-Security-Policy": "sandbox",
    })
