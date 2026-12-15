"""Review criteria, read-only tools, case audit, reviewer notes, and decisions."""

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.core.errors import WorkflowError
from app.workflows import case_decision
from app.services.policies.library import applied_edition
from app.dependencies.access import Authenticated, Database, deny, record
from ..presenters import active_analysis, case_detail, criteria_projection, redact, utc
from app.schemas import DecisionRequest, ReviewerNoteRequest
from app.schemas.review import FeedbackReview
from app.services.cases.feedback import feedback_view, review_feedback
from app.agents.copilot.tools import ReadTool, policy_summary, run_read_tool
from app.database.models import Audit, Case, ReviewerNote
from .shared import require_capability, require_case


router = APIRouter(prefix="/api/cases/{case_id}")


@router.get("/policy/pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def applied_policy_pdf(case_id: str, document_version: int, record_id: str,
                       db: Database, principal: Authenticated) -> Response:
    action = "case_policy_pdf"
    item = require_case(db, principal, case_id, action)
    require_capability(db, principal, "review_documents", action, item.id)
    if document_version != item.document_version:
        deny(db, principal, action, "stale_document_version", status=409, case_id=item.id)
    analysis = active_analysis(db, item)
    edition = applied_edition(db, analysis.result) if analysis else None
    if not edition or edition.id != record_id:
        deny(db, principal, action, "policy_not_found", status=404, case_id=item.id)
    data = edition.data
    record(db, principal, action, "allowed", case_id=item.id,
           details={"policy_version_id": edition.id, "document_version": document_version})
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": 'inline; filename="policy.pdf"',
        "Content-Security-Policy": "frame-ancestors 'self'; script-src 'none'; object-src 'self'",
    })


@router.get("/criteria")
def case_criteria(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "criteria_view")
    require_capability(db, principal, "review_documents", "criteria_view", item.id)
    analysis = active_analysis(db, item)
    result = analysis.result if analysis else {}
    record(db, principal, "criteria_view", "allowed", case_id=item.id)
    return {"criteria": criteria_projection(item, result), "policy": policy_summary(result)}


@router.get("/tools/{tool}")
def read_tool(case_id: str, tool: ReadTool, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "copilot_tool")
    require_capability(db, principal, "copilot", "copilot_tool", item.id)
    result = run_read_tool(db, item, tool, principal)
    record(db, principal, "copilot_tool", "allowed", case_id=item.id, details={"tool": tool})
    return {"tool": tool, "result": result}


@router.get("/audit")
def case_audit(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "audit_view")
    require_capability(db, principal, "review_documents", "audit_view", item.id)
    events = db.scalars(select(Audit).where(Audit.case_id == item.id).order_by(
        Audit.created_at.desc(), Audit.id,
    ).limit(100))
    result = [{"event": e.action, "at": utc(e.created_at), "account": e.actor_id,
               "role": e.actor_role, "outcome": e.outcome} for e in events]
    record(db, principal, "audit_view", "allowed", case_id=item.id)
    return {"events": result}


def _note_view(item: Case, note: ReviewerNote) -> dict:
    return {
        "id": note.id, "account": note.account, "role": note.role, "created_at": utc(note.created_at),
        "text": redact(item, note.text, review_text=True),
    }


@router.get("/reviewer-notes")
def reviewer_notes(case_id: str, db: Database, principal: Authenticated) -> dict:
    action = "reviewer_notes_view"
    item = require_case(db, principal, case_id, action)
    require_capability(db, principal, "review_documents", action, item.id)
    # Include prior receipts after merges without rewriting the original notes.
    receipts = select(Case.id).where(Case.id == item.id).cte(recursive=True)
    receipts = receipts.union_all(select(Case.id).where(Case.merged_into == receipts.c.id))
    notes = db.scalars(select(ReviewerNote).where(ReviewerNote.case_id.in_(select(receipts.c.id)))
                       .order_by(ReviewerNote.created_at, ReviewerNote.id))
    result = [_note_view(item, note) for note in notes]
    record(db, principal, action, "allowed", case_id=item.id)
    return {"notes": result}


@router.post("/reviewer-notes")
def add_reviewer_note(case_id: str, body: ReviewerNoteRequest, db: Database, principal: Authenticated) -> dict:
    action = "reviewer_note_add"
    item = require_case(db, principal, case_id, action)
    require_capability(db, principal, "review_documents", action, item.id)
    text = redact(item, body.text, review_text=True).strip()
    if not text or "\x00" in text:
        deny(db, principal, action, "invalid_request", status=422, case_id=item.id)
    note = ReviewerNote(case_id=item.id, account=principal.account, role=principal.role, text=text)
    db.add(note)
    db.flush()
    record(db, principal, action, "allowed", case_id=item.id, details={"note_id": note.id})
    return _note_view(item, note)


@router.post("/decisions")
def decide(case_id: str, body: DecisionRequest, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "decision")
    capability = "approve_clear" if principal.role == "nurse" and body.outcome == "approved" else "decide"
    require_capability(db, principal, capability, "decision", item.id)
    reference = item.id
    reason = redact(item, body.reason, review_text=True) if body.reason else None
    try:
        case_decision.decide(
            db, case_id=reference, reviewer_id=principal.account, reviewer_role=principal.role,
            outcome=body.outcome, reason=reason, document_version=body.document_version,
            feedback_code=body.feedback_code,
        )
    except WorkflowError as error:
        deny(db, principal, "decision", error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


def _feedback_case(db: Database, principal: Authenticated, case_id: str, action: str) -> Case:
    case = require_case(db, principal, case_id, action)
    require_capability(db, principal, "review_documents", action, case.id)
    require_capability(db, principal, "decide", action, case.id)
    return case


@router.get("/feedback")
def feedback(case_id: str, db: Database, principal: Authenticated) -> dict:
    action = "feedback_view"
    case = _feedback_case(db, principal, case_id, action)
    reference = case.id
    try:
        result = feedback_view(db, case)
    except WorkflowError as error:
        deny(db, principal, action, error.code, status=error.status_code, case_id=reference)
    record(db, principal, action, "allowed", case_id=reference)
    return result


@router.post("/feedback/{decision_id}")
def update_feedback(case_id: str, decision_id: str, body: FeedbackReview,
                    db: Database, principal: Authenticated) -> dict:
    action = "feedback_review"
    reference = _feedback_case(db, principal, case_id, action).id
    try:
        result, outcome = review_feedback(db, reference, decision_id, body)
    except WorkflowError as error:
        deny(db, principal, action, error.code, status=error.status_code, case_id=reference)
    record(db, principal, action, outcome, case_id=reference, details={
        "decision_id": decision_id, "document_version": body.document_version,
        "synthetic_id": body.synthetic_id, "fixture_digest": body.fixture_digest,
    })
    return result
