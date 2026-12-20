"""Case copilot and conversation history."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.copilot.agent import PATIENT_TOOLS
from app.agents.copilot.progress import report
from app.agents.copilot.streaming import stream
from app.dependencies.access import Authenticated, Database, deny, record
from app.services.auth import COOKIE_NAME, Principal, authenticate
from ..presenters import FINAL_STATUSES, case_summary, utc
from app.schemas import CopilotRequest
from app.libs.ai.model_client import AnalysisUnavailable
from app.database.models import Analysis, Audit, Case
from app.workflows import copilot as copilot_workflow
from .shared import require_capability, require_case


router = APIRouter(prefix="/api/cases/{case_id}/copilot")


_TOPICS = {"case_info", "case_evidence", "expedited_risk", "eligibility", "history", "code"}
_TOPICS.update(PATIENT_TOOLS)
_HISTORY_INTENTS = _TOPICS | {"unsupported_question", "unavailable"}


def _time_left(delta: timedelta) -> str:
    seconds = delta.total_seconds()
    if seconds == 0:
        return "due now"
    minutes = int(abs(seconds) // 60)
    duration = "less than 1 minute" if not minutes else f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{duration} {'overdue' if seconds < 0 else 'remaining'}"


def _next_step(case: Case) -> str:
    if case.status == "pended_info":
        return "Follow up on the outstanding information request."
    if case.status == "awaiting_second_review":
        return "Contact the second reviewer."
    if case.status in {"received", "analyzing"}:
        return "Check processing progress and escalate delays."
    if case.missing_fields:
        return "Verify the missing intake fields."
    return "Review the evidence with the responsible clinician."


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
        remaining_text = _time_left(utc(case.deadline_at) - current)
        case_data = case_summary(case, result={"recommendation": case_recommendation})
        rows.append(f"- {case_data['case_number']}: {remaining_text}. {case_data['reason']} {_next_step(case)}")
    return ("Expedited cases due within 24 hours or overdue:\n" + "\n".join(rows)
            if rows else "No expedited cases are due within 24 hours or overdue.")


def _copilot_events(db: Session, item: Case, principal: Principal):
    return db.scalars(select(Audit).where(
        Audit.case_id == item.id,
        Audit.actor_id == principal.account,
        Audit.action == "copilot",
    ).order_by(Audit.created_at.desc(), Audit.id).limit(20))


@router.get("")
def copilot_history(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "copilot")
    require_capability(db, principal, "copilot", "copilot", item.id)
    turns = [
        {"intent": event.details["intent"], "at": utc(event.created_at),
         "document_version": event.details.get("document_version")}
        for event in _copilot_events(db, item, principal)
        if event.details.get("intent") in _HISTORY_INTENTS
    ]
    record(db, principal, "copilot_history", "allowed", case_id=item.id)
    return {"turns": turns}


@router.post("/stream", response_model=None)
@router.post("", response_model=None)
def copilot(case_id: str, body: CopilotRequest, request: Request, db: Database, principal: Authenticated):
    item = require_case(db, principal, case_id, "copilot")
    require_capability(db, principal, "copilot", "copilot", item.id)
    if body.document_version is not None and body.document_version != item.document_version:
        deny(db, principal, "copilot", "case_changed", status=409, case_id=item.id)
    question = body.question
    previous_intent = None
    if not body.previous:
        previous_intent = next((
            event.details["intent"]
            for event in _copilot_events(db, item, principal)
            if event.details.get("document_version") == item.document_version
            and event.details.get("intent") in _TOPICS
        ), None)
    version = item.document_version
    member_id = item.member_id
    analysis_id = _analysis_id(db, item)
    # End the read snapshot before local inference. Queue polling writes its own audit.
    db.commit()
    def work():
        return _answer(db, item, principal, question, previous_intent, body, request, version, member_id, analysis_id)
    if request.url.path.endswith("/stream"):
        return stream(work, lambda: _cancel(db, principal, case_id))
    return work()


def _cancel(db, principal, case_id):
    db.rollback()
    record(db, principal, "copilot", "cancelled", case_id=case_id)


def _analysis_id(db, item):
    return db.scalar(select(Analysis.id).where(
        Analysis.case_id == item.id, Analysis.document_version == item.document_version,
    ))


def _answer(db, item, principal, question, previous_intent, body, request, version, member_id, analysis_id):
    metrics = {}
    try:
        intent, answer, citations = copilot_workflow.run(
            db, item, principal, question, previous_intent, _due_answer,
            metrics, previous_question=body.previous,
        )
        mode = "agent"
    except AnalysisUnavailable:
        intent = "unavailable"
        answer = "Copilot couldn’t answer this question. Please try again."
        citations = []
        mode = "fallback"
    report("validating")
    db.commit()
    if authenticate(db, request.cookies.get(COOKIE_NAME)) != principal:
        deny(db, principal, "copilot", "session_required", status=401, case_id=item.id)
    db.refresh(item)
    if (item.document_version != version or item.member_id != member_id or item.merged_into
            or (intent == "case_evidence" and _analysis_id(db, item) != analysis_id)):
        deny(db, principal, "copilot", "case_changed", status=409, case_id=item.id)
    record(db, principal, "copilot", "allowed", case_id=item.id, details={
        "intent": intent, "document_version": item.document_version, "citation_count": len(citations),
        "mode": mode, **metrics,
    })
    return {"answer": answer, "citations": citations, "mode": mode,
            **({"fallback_reason": metrics["fallback_reason"]} if "fallback_reason" in metrics else {}),
            **({"provider": metrics["provider"]} if mode == "agent" else {})}
