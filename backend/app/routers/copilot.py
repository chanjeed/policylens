"""Case copilot, conversation history, and fallback answers."""

from datetime import UTC, datetime, timedelta
from functools import partial
import re

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.copilot import agent as copilot_agent
from app.dependencies.access import Authenticated, Database, deny, record
from app.services.auth import COOKIE_NAME, Principal, authenticate
from ..presenters import FINAL_STATUSES, active_analysis, case_summary, criteria_projection, redact, utc
from app.schemas import CopilotRequest
from app.agents.copilot.tools import ReadTool, policy_summary, run_read_tool, tool_answer
from app.libs.ai.model_client import AnalysisUnavailable
from app.database.models import Analysis, Audit, Case
from .shared import require_capability, require_case


router = APIRouter(prefix="/api/cases/{case_id}/copilot")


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


def _evidence_answer(item: Case, analysis: Analysis | None, *, question: str) -> tuple[str, list[dict]]:
    if analysis is None:
        return "An analysis for the current document version is unavailable. A reviewer must verify the evidence.", []
    result = analysis.result
    criteria = criteria_projection(item, result)
    pending = [criterion for criterion in criteria if criterion["status"] != "met"]
    if not criteria:
        return "A reviewer must confirm the applicable policy and evidence before making a decision.", []
    summary = re.search(r"summari[sz]e|summary|source pages|要約|概要", question, re.I)
    selected = criteria if summary else (pending or criteria)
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
        if summary and citation:
            lines.append(f"  {citation['text']}")
        if criterion["status"] != "met" and criterion["required_documents"]:
            lines.append("  Documentation to verify: " + ", ".join(criterion["required_documents"]))
    return heading + status + "\n" + "\n".join(lines), citations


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


@router.post("")
def copilot(case_id: str, body: CopilotRequest, request: Request, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "copilot")
    require_capability(db, principal, "copilot", "copilot", item.id)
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
            db, item, principal, question, previous_intent, _due_answer,
            partial(_evidence_answer, question=question), metrics, previous_question=body.previous,
        )
        mode = "agent"
    except AnalysisUnavailable:
        intent, answer, citations = _fallback(db, item, principal, question, previous_intent, tool)
        mode = "fallback"
    db.commit()
    if authenticate(db, request.cookies.get(COOKIE_NAME)) != principal:
        deny(db, principal, "copilot", "session_required", status=401, case_id=item.id)
    db.refresh(item)
    if item.document_version != version or item.merged_into:
        deny(db, principal, "copilot", "case_changed", status=409, case_id=item.id)
    record(db, principal, "copilot", "allowed", case_id=item.id, details={
        "intent": intent, "document_version": item.document_version, "citation_count": len(citations),
        "mode": mode, **metrics,
    })
    return {"answer": answer, "citations": citations, "mode": mode,
            **({"provider": metrics["provider"]} if mode == "agent" else {})}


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
        answer, citations = _evidence_answer(item, active_analysis(db, item), question=question)
    else:
        intent = "unsupported_question"
        answer = "Ask about this case's policy evidence or expedited deadline risk."
    return intent, answer, citations
