"""Review criteria, read-only tools, case audit, and decisions."""

from fastapi import APIRouter
from sqlalchemy import select

from app.core.errors import WorkflowError
from app.services.cases import decisions
from app.dependencies.access import Authenticated, Database, deny, record
from ..presenters import active_analysis, case_detail, criteria_projection, redact, utc
from app.schemas import DecisionRequest
from app.agents.copilot.tools import ReadTool, policy_summary, run_read_tool
from app.database.models import Audit
from .shared import require_capability, require_case


router = APIRouter(prefix="/api/cases/{case_id}")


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


@router.post("/decisions")
def decide(case_id: str, body: DecisionRequest, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "decision")
    require_capability(db, principal, "decide", "decision", item.id)
    reference = item.id
    reason = redact(item, body.reason) if body.reason else None
    try:
        decisions.decide(db, case_id=reference, reviewer_id=principal.account, reviewer_role=principal.role,
                        outcome=body.outcome, reason=reason, document_version=body.document_version)
    except WorkflowError as error:
        deny(db, principal, "decision", error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)
