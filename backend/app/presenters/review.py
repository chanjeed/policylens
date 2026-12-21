"""Clinical analysis, evidence, decisions and review history."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Analysis, Audit, Case, Decision, Job
from app.services.policies.library import applied_edition
from app.services.analysis.clinical_summary import clinical_summary
from .common import redact, utc


def active_analysis(db: Session, case: Case) -> Analysis | None:
    return db.scalar(select(Analysis).where(
        Analysis.case_id == case.id, Analysis.document_version == case.document_version,
    ))


def recommendation_source(db: Session, case: Case, result: dict[str, Any]) -> str:
    if result.get("fixture"):
        return "scripted"
    calls = result.get("model_calls")
    if type(calls) is not int or calls < 0:
        return "unknown"
    if calls == 0:
        return "no_model"
    # The counter also includes embeddings and failed requests. Check the worker's
    # generation event for this document version, independent of Copilot activity.
    generation = select(Audit.id).join(Job, Job.id == Audit.details["job_id"].as_string()).where(
        Job.case_id == case.id, Job.document_version == case.document_version, Job.status == "completed",
        Audit.case_id == case.id, Audit.actor_id == "analysis-worker", Audit.action == "model_call",
        Audit.outcome == "recorded", Audit.details["stage"].as_string() == "generation",
    ).limit(1)
    return "model" if db.scalar(generation) else "unknown"


def criteria_projection(case: Case, result: dict[str, Any]) -> list[dict[str, Any]]:
    criteria = result.get("criteria", result.get("criteria_results", []))
    output = []
    for criterion in criteria:
        criterion_id = str(criterion.get("criterion_id", criterion.get("id", "")))
        status = criterion.get("status", criterion.get("result"))
        if not criterion_id or status not in {"met", "not_met", "unclear"}:
            continue
        citation = criterion.get("citation")
        if citation is None and criterion.get("citations"):
            citation = criterion["citations"][0]
        projected_citation = None
        if (citation and citation.get("document_id") and isinstance(citation.get("page"), int)
                and (citation.get("text") or citation.get("excerpt") or citation.get("quote"))):
            projected_citation = {
                "document_id": citation["document_id"],
                "page": citation["page"],
                "text": redact(case, str(citation.get("text") or citation.get("excerpt") or citation.get("quote") or ""),
                               review_text=True),
            }
        if status == "met" and not projected_citation:
            status = "unclear"
        output.append({
            "criterion_id": criterion_id,
            "policy_page": criterion.get("policy_page"),
            "supporting_policy_pages": criterion.get("supporting_policy_pages") or [],
            "status": status,
            "description": redact(case, str(
                criterion.get("description") or criterion.get("criterion_text")
                or criterion.get("label") or criterion.get("explanation") or criterion_id
            ), review_text=True),
            "citation": projected_citation,
            "required_documents": [redact(case, label, review_text=True) for label in criterion.get("required_documents", [])
                                   if isinstance(label, str)],
        })
    return output


def review_projection(db: Session, case: Case, result: dict[str, Any], account: str) -> dict[str, Any]:
    workflow_events = {
        "submit", "intake", "intake_fax", "intake_json", "add_document",
        "information_request", "information_response", "analysis", "clinical_analysis",
        "decision", "decision_recorded", "decision_finalized",
    }
    allowed_event = Audit.action.in_(["reviewer_note_add", "withdraw"]) & (Audit.outcome == "allowed")
    records = db.scalars(select(Audit).where(
        Audit.case_id == case.id, Audit.action.in_(workflow_events) | allowed_event,
    ).order_by(Audit.created_at.desc()).limit(20)).all()
    decisions = db.scalars(select(Decision).where(Decision.case_id == case.id).order_by(
        Decision.created_at.desc(), Decision.id,
    )).all()
    final = next((decision for decision in decisions if decision.confirmed), None)
    first = next((d for d in decisions if d.document_version == case.document_version
                  and case.status == "awaiting_second_review" and not d.confirmed), None)
    decisions_by_id = {decision.id: decision for decision in decisions}
    history = []
    for record in records:
        event = {"event": record.action, "at": utc(record.created_at),
                 "outcome": record.outcome, "actor": record.actor_id}
        if record.action in {"decision", "decision_recorded", "decision_finalized"}:
            decision = decisions_by_id.get(record.details.get("decision_id"))
            if decision and record.outcome == "awaiting_second_review":
                event["first_decision"] = decision.outcome
            if decision and decision.reason:
                event["reason"] = redact(case, decision.reason, review_text=True)
        if record.action == "withdraw":
            event["reason"] = record.details["reason"]
        history.append(event)
    policy = result.get("policy") or {}
    edition = applied_edition(db, result)
    recommendation = result.get("ai_recommendation", result.get("recommendation"))
    excerpts = clinical_summary(result, result.get("clinical_summary"))
    return dict(
        clinical_summary=[{**item, "text": redact(case, item["text"], review_text=True)} for item in excerpts],
        ai_recommendation="pend_for_review" if recommendation == "manual_review" else recommendation,
        recommendation_source=recommendation_source(db, case, result) if recommendation else None,
        policy_id=policy.get("id") or (redact(case, case.policy_id) if case.policy_id else None),
        policy_version=policy.get("version"),
        applied_policy={
            "record_id": edition.id, "id": policy["id"], "version": policy["version"],
            "title": edition.definition["title"],
        } if edition else None,
        criteria=criteria_projection(case, result),
        final_decision=("partial" if final.outcome == "partially_approved" else final.outcome) if final else None,
        second_review_pending=case.status == "awaiting_second_review",
        approval_reason_optional=result.get("recommendation") in ("approve", "approved"),
        **({"first_outcome": "partial" if first.outcome == "partially_approved" else first.outcome,
            "already_signed": first.reviewer_id == account} if first else {}),
        history=history,
    )
