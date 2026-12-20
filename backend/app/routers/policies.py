"""System administrator interface for public and synthetic coverage policies."""

from io import BytesIO
from statistics import median
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.services.analysis.passages import MAX_PASSAGES, policy_passages
from app.dependencies.access import Authenticated, Database, deny, record
from app.services.auth import Principal
from app.services.documents.validation import MAX_DOCUMENT_BYTES, document_identity, safe_filename
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.database.models import Analysis, Audit, PolicyChunk, PolicyVersion
from app.libs.ocr import MAX_PAGES
from app.observability.telemetry import span
from app.services.policies.extraction_job import EXTRACTION_LEASE, EXTRACTION_TIMEOUT_SECONDS
from app.services.policies.index import index_status, search_index
from app.services.policies.library import Definition, Source, blank_definition, new_version_definition, publish
from app.services.policies.search import bm25, embedding_functions, rank_passages
from app.core.errors import WorkflowError
from app.core.time import utc


router = APIRouter(prefix="/api/policies", tags=["Policy library"])


def require_admin(db: Database, principal: Authenticated) -> Principal:
    if not principal.permits("manage_policies"):
        deny(db, principal, "policy_access", "permission_required")
    return principal


Admin = Annotated[Principal, Depends(require_admin)]


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)


class Edit(Revision):
    definition: Definition


class Confirmation(Revision):
    confirmed: StrictBool


class Search(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=200)


def extraction_progress(db: Session, rows: list[PolicyVersion]) -> dict[str, dict]:
    active = {row.id: row for row in rows if row.status == "extracting" and row.lease_until}
    if not active:
        return {}
    durations = db.scalars(
        select(Audit.details["duration_seconds"].as_integer()).where(
            Audit.action == "policy_extract", Audit.outcome == "completed",
            Audit.details["duration_seconds"].as_integer() > 0,
        ).order_by(Audit.created_at.desc()).limit(10)
    ).all()
    progress = {}
    for key, row in active.items():
        started = utc(row.lease_until) - EXTRACTION_LEASE
        progress[key] = {"extraction_started_at": started, "extraction_stage": "reading",
                         "extraction_stage_started_at": started,
                         "extraction_timeout_seconds": EXTRACTION_TIMEOUT_SECONDS}
        if len(durations) >= 3:
            progress[key]["estimated_duration_seconds"] = round(median(durations))
    events = db.scalars(select(Audit).where(
        Audit.action == "policy_extract_stage",
        Audit.details["policy_version_id"].as_string().in_(list(active)),
        Audit.created_at >= min(item["extraction_started_at"] for item in progress.values()),
    ).order_by(Audit.created_at))
    for event in events:
        key = event.details["policy_version_id"]
        if event.details["revision"] == active[key].revision:
            progress[key].update(extraction_stage=event.outcome, extraction_stage_started_at=utc(event.created_at))
            for field in ("extraction_batch", "extraction_batch_count", "extraction_timeout_seconds"):
                if field in event.details:
                    progress[key][field] = event.details[field]
    return progress


def summary(row: PolicyVersion) -> dict:
    definition = row.definition.copy()
    base = definition.pop("base_edition_id", None)
    return {
        **({"base_edition_id": base} if base else {}),
        "id": row.id, "filename": row.filename, "status": row.status, "revision": row.revision,
        "created_at": utc(row.created_at), "error_code": row.error_code, "definition": definition,
    }


def find(db: Database, admin: Admin, policy_id: str) -> PolicyVersion:
    row = db.get(PolicyVersion, policy_id)
    if row is None:
        deny(db, admin, "policy_access", "policy_not_found", status=404)
    return row


Edition = Annotated[PolicyVersion, Depends(find)]


def check_change(db: Session, admin: Principal, row: PolicyVersion, body: Revision, allowed: set[str]) -> None:
    if row.revision != body.revision:
        deny(db, admin, "policy_change", "stale_revision", status=409)
    if row.status not in allowed:
        deny(db, admin, "policy_change", "invalid_policy_state", status=409)


def save(db: Session, admin: Principal, row: PolicyVersion, action: str) -> dict:
    try:
        db.flush()
        result = summary(row)
        details = {"policy_version_id": row.id, "revision": row.revision}
        if action in {"policy_upload", "policy_copy"} and "base_edition_id" in row.definition:
            details["base_edition_id"] = row.definition["base_edition_id"]
        record(db, admin, action, row.status, details=details)
        return result
    except (StaleDataError, IntegrityError):
        # Covers competing saves and concurrent claims on the same edition or date.
        deny(db, admin, action, "stale_revision", status=409)


@router.get("")
def list_policies(db: Database, admin: Admin) -> dict:
    rows = list(db.scalars(select(PolicyVersion).order_by(PolicyVersion.created_at.desc())))
    progress = extraction_progress(db, rows)
    return {"policies": [{**summary(row), **progress.get(row.id, {})} for row in rows]}


@router.post("", status_code=202)
def upload(db: Database, admin: Admin, source: Annotated[Source, Form()], file: Annotated[UploadFile, File()],
           base_edition_id: Annotated[str | None, Form(max_length=36)] = None) -> dict:
    data = file.file.read(MAX_DOCUMENT_BYTES + 1)
    try:
        document_identity(data)
        pdf = PdfReader(BytesIO(data))
        if pdf.is_encrypted or not 1 <= len(pdf.pages) <= MAX_PAGES:
            raise ValueError("Unsupported PDF")
    except (PdfReadError, ValueError, OSError, EOFError, KeyError, TypeError, IndexError):
        deny(db, admin, "policy_upload", "invalid_pdf", status=422)
    definition = blank_definition(source)
    if base_edition_id is not None:
        base = db.get(PolicyVersion, base_edition_id, with_for_update=True)
        if base is None:
            deny(db, admin, "policy_upload", "policy_not_found", status=404)
        if base.status not in {"published", "retired"} or source != base.definition["source"]:
            deny(db, admin, "policy_upload", "invalid_policy_state", status=409)
        definition = new_version_definition(db, base)
    row = PolicyVersion(filename=safe_filename(file.filename or "policy.pdf"), data=data, definition=definition)
    db.add(row)
    return save(db, admin, row, "policy_upload")


@router.get("/{policy_id}")
def detail(db: Database, row: Edition) -> dict:
    events = db.scalars(
        select(Audit).where(Audit.case_id.is_(None), Audit.details["policy_version_id"].as_string() == row.id)
        .order_by(Audit.created_at.desc())
    )
    history = [{"actor": e.actor_id, "action": e.action, "at": utc(e.created_at)}
               for e in events if e.action != "policy_extract_stage"]
    return {**summary(row), **extraction_progress(db, [row]).get(row.id, {}),
            "pages": row.pages, "history": history, "index_status": index_status(db, row)}


@router.get("/{policy_id}/pdf")
def source_pdf(db: Database, admin: Admin, row: Edition) -> Response:
    data = row.data
    record(db, admin, "policy_pdf", "allowed", details={"policy_version_id": row.id})
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": 'inline; filename="policy.pdf"',
        "Content-Security-Policy": "frame-ancestors 'self'; script-src 'none'; object-src 'self'",
    })


@router.put("/{policy_id}")
def edit(db: Database, admin: Admin, row: Edition, body: Edit) -> dict:
    check_change(db, admin, row, body, {"draft"})
    try:
        checked = body.definition.checked(row.pages)
        if "base_edition_id" in row.definition:
            if any(checked[key] != row.definition[key] for key in ("plan_id", "policy_id", "source")):
                deny(db, admin, "policy_edit", "policy_identity_changed", status=409)
            checked["base_edition_id"] = row.definition["base_edition_id"]
        row.definition = checked
    except WorkflowError as error:
        deny(db, admin, "policy_edit", error.code, status=error.status_code)
    row.error_code = None
    return save(db, admin, row, "policy_edit")


@router.post("/{policy_id}/copy", status_code=201)
def copy_edition(db: Database, admin: Admin, policy_id: str, body: Revision) -> dict:
    base = db.get(PolicyVersion, policy_id, with_for_update=True)
    if base is None:
        deny(db, admin, "policy_copy", "policy_not_found", status=404)
    check_change(db, admin, base, body, {"published"})
    proposed = new_version_definition(db, base)
    # A published effective date is already reserved. Require an explicit new date.
    definition = {**base.definition, "base_edition_id": base.id,
                  "version": proposed["version"], "effective_date": ""}
    draft = PolicyVersion(filename=base.filename, data=base.data, pages=base.pages,
                          definition=definition, status="draft")
    db.add(draft)
    return save(db, admin, draft, "policy_copy")


@router.post("/{policy_id}/publish")
def confirm_publication(db: Database, admin: Admin, row: Edition, body: Confirmation) -> dict:
    check_change(db, admin, row, body, {"draft", "retired"})
    if not body.confirmed or "review_summary" in row.definition:
        deny(db, admin, "policy_publish", "review_required", status=422)
    try:
        publish(db, row)
    except ValidationError:
        deny(db, admin, "policy_publish", "invalid_policy", status=422)
    except WorkflowError as error:
        deny(db, admin, "policy_publish", error.code, status=error.status_code)
    return save(db, admin, row, "policy_publish")


@router.post("/{policy_id}/retire")
def retire(db: Database, admin: Admin, row: Edition, body: Revision) -> dict:
    check_change(db, admin, row, body, {"published"})
    row.status = "retired"
    row.index_due_at = None
    row.index_error = None
    row.effective_key = None
    return save(db, admin, row, "policy_retire")


@router.post("/{policy_id}/delete", status_code=204)
def delete_edition(db: Database, admin: Admin, policy_id: str, body: Confirmation) -> Response:
    row = db.get(PolicyVersion, policy_id, with_for_update=True)
    if row is None:
        deny(db, admin, "policy_delete", "policy_not_found", status=404)
    check_change(db, admin, row, body, {"pending", "draft", "failed", "retired"})
    if not body.confirmed:
        deny(db, admin, "policy_delete", "confirmation_required", status=422)
    # Include older document versions, even when a case has since been reanalyzed.
    reference = select(Analysis.id).where(
        Analysis.result["policy"]["path"].as_string() == f"library/{row.id}"
    ).limit(1)
    if db.scalar(reference) is not None:
        deny(db, admin, "policy_delete", "policy_in_use", status=409)
    details = {"policy_version_id": row.id, "revision": row.revision, "status": row.status}
    try:
        db.execute(delete(PolicyChunk).where(PolicyChunk.edition == row.id))
        db.delete(row)
        record(db, admin, "policy_delete", "deleted", details=details)
    except (StaleDataError, IntegrityError):
        deny(db, admin, "policy_delete", "stale_revision", status=409)
    return Response(status_code=204)


@router.post("/{policy_id}/retry", status_code=202)
def retry(db: Database, admin: Admin, row: Edition, body: Revision) -> dict:
    check_change(db, admin, row, body, {"failed", "draft"})
    if not row.error_code:
        deny(db, admin, "policy_retry", "invalid_policy_state", status=409)
    row.error_code = None
    row.status = "pending"
    return save(db, admin, row, "policy_retry")


@router.post("/{policy_id}/search")
def test_search(db: Database, admin: Admin, row: Edition, body: Search) -> dict:
    if not row.pages:
        deny(db, admin, "policy_search", "invalid_policy_state", status=409)
    ready = index_status(db, row) == "ready"
    record(db, admin, "policy_search", "allowed", details={"policy_version_id": row.id})
    with span("rag.search", query_count=1) as search:
        return _search(db, row, body, ready, search)


def _search(db, row, body, ready, search):
    mode = "Keyword only · long document"
    status = "keyword"
    if ready:
        try:
            embed, embed_queries = embedding_functions(OllamaClient())
            vectors = (embed_queries or embed)([body.query])
            results = search_index(db, row.id, [body.query], vectors)
            if results is not None:
                search.set(status="indexed", hit_count=len(results[0]))
                return {"mode": "Hybrid · saved index", "hits": [
                    {"page": p.page, "text": p.text} for p in results[0]
                ]}
        except AnalysisUnavailable:
            status = "fallback"
            mode = "Keyword only · hybrid search unavailable"
    passages = policy_passages(row.id, row.pages)
    # Bound model work on large uploads. Clearly label a keyword-only preview.
    hits = None
    if not ready and len(passages) <= MAX_PASSAGES:
        try:
            embed, embed_queries = embedding_functions(OllamaClient())
            hits = rank_passages([body.query], passages, embed, embed_queries=embed_queries)[0]
            mode = "Hybrid"
            status = "on_demand"
        except AnalysisUnavailable:
            status = "fallback"
            mode = "Keyword only · hybrid search unavailable"
    if hits is None:
        scores = bm25(body.query, [p.text for p in passages])
        order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        hits = [passages[i] for i in order[:4] if scores[i] > 0]
    search.set(status=status, hit_count=len(hits))
    return {"mode": mode, "hits": [{"page": p.page, "text": p.text} for p in hits]}
