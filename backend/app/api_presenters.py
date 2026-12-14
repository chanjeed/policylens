"""Role-scoped projections of review records and citations."""

from datetime import UTC, datetime
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import content_match
from .api_auth import Principal, demo_fax_preview_enabled
from .models import Analysis, Audit, Case, Decision, Document, InformationRequest, Job
from .policy_library import published_policies
from .policy_match import DEFAULT_PLAN, select_policy, service_code_for_match
from .policy_search import effective_policies
from .privacy import known_identifiers, sanitize_text, sanitized_value
from .request_suggestions import request_suggestions


FINAL_STATUSES = {"approved", "denied", "partial", "partially_approved", "withdrawn"}
INTAKE_FIELDS = {
    "member", "member_id", "provider", "provider_id", "provider_npi", "requested_service",
    "procedure_code", "service_code", "diagnosis_codes", "urgency", "service_date",
    "request_date", "dates_of_service", "plan_id", "policy_id",
}
REVIEW_FIELDS = INTAKE_FIELDS | {
    "findings", "clinical_findings", "clinical_context", "supporting_findings", "age",
}
DIRECT_FIELDS = {"member", "member_id", "provider", "provider_id", "provider_npi"}
DOCUMENT_FIELDS = {"attachment", "attachments", "documents"}
VISIBLE_GAPS = REVIEW_FIELDS | DOCUMENT_FIELDS | {"applicable_policy"}

POLICY_GUIDANCE = {
    "missing_plan": (
        "No plan ID was supplied. Analysis uses the demo plan as a fallback.",
        "Verify the member’s plan with the intake team before relying on the fallback.",
    ),
    "missing_service": (
        "A service code is missing.",
        "Check the original request and have intake enter the confirmed service code.",
    ),
    "no_published_plan": (
        "No published policies were found for this plan.",
        "Verify the plan ID and ask the policy administrator to check publication status.",
    ),
    "no_effective_edition": (
        "No published edition for this plan was effective on the receipt date.",
        "Ask the policy administrator to check the effective dates for this plan.",
    ),
    "no_service_match": (
        "No effective policy for this plan matches the requested service.",
        "Check the service code against the request. If correct, ask the policy administrator to verify coverage rules.",
    ),
    "policy_id_mismatch": (
        "The requested policy ID does not match the effective policies for this service.",
        "Verify the requested policy ID with the policy administrator.",
    ),
    "policy_version_mismatch": (
        "The requested policy version does not match an effective edition for this service.",
        "Confirm which edition applied on the receipt date with the policy administrator.",
    ),
    "multiple_matches": (
        "Multiple effective policies match this request.",
        "Ask the policy administrator to confirm which policy applies.",
    ),
    "matched": (
        "One policy now matches in the published catalog. The case still has an unresolved policy flag.",
        "Verify the current match with the review team before proceeding.",
    ),
}


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def redact(case: Case, text: str) -> str:
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
    return sanitize_text(text, identifiers, reference_date=case.received_at)


def _policy_diagnostic(db: Session, case: Case, result: dict) -> dict:
    """Explain a current catalog lookup without changing the saved review."""
    received_date = utc(case.received_at).date().isoformat()
    plan_id = case.plan_id or DEFAULT_PLAN
    extracted = result.get("extracted", {})
    service_code = service_code_for_match(case.service_code, {**case.extracted, **extracted})
    if not service_code:
        code = "missing_service"
    elif not case.plan_id:
        code = "missing_plan"
    else:
        catalog = published_policies(db)
        effective = tuple(effective_policies(catalog, plan_id, received_date))
        if not effective and not any(p.plan_id.casefold() == plan_id.casefold() for p in catalog):
            code = "no_published_plan"
        else:
            _, code = select_policy(
                effective, service_code=service_code, service_type=result.get("service_type"),
                policy_id=case.policy_id, policy_version=result.get("policy_version"),
            )
    message, next_step = POLICY_GUIDANCE[code]
    if code == "missing_service" and not case.plan_id:
        message += " " + POLICY_GUIDANCE["missing_plan"][0]
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted, extracted)

    def display_code(value: str) -> str:
        # Intake can contain free text, even though published policy codes cannot.
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value):
            return "[redacted]"
        return sanitize_text(value, identifiers, reference_date=case.received_at)

    return {
        "code": code, "message": message, "next_step": next_step,
        "plan_id": display_code(plan_id), "service_code": display_code(service_code) if service_code else None,
        "received_date": received_date,
    }


def active_analysis(db: Session, case: Case) -> Analysis | None:
    return db.scalar(select(Analysis).where(
        Analysis.case_id == case.id, Analysis.document_version == case.document_version,
    ))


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
                "text": redact(case, str(citation.get("text") or citation.get("excerpt") or citation.get("quote") or "")),
            }
        if status == "met" and not projected_citation:
            status = "unclear"
        output.append({
            "criterion_id": criterion_id,
            "status": status,
            "description": redact(case, str(
                criterion.get("description") or criterion.get("criterion_text")
                or criterion.get("label") or criterion.get("explanation") or criterion_id
            )),
            "citation": projected_citation,
            "required_documents": [redact(case, label) for label in criterion.get("required_documents", [])
                                   if isinstance(label, str)],
        })
    return output


def _reason(case: Case, result: dict[str, Any]) -> str:
    if case.status in FINAL_STATUSES:
        return "Review complete."
    if case.status == "awaiting_second_review":
        return "Waiting for a second reviewer."
    if case.status == "pended_info":
        return "Waiting for a provider response."
    if case.status == "analyzing":
        return "Clinical evidence analysis is in progress."
    if case.status == "received":
        return "Waiting for document processing."
    if case.missing_fields:
        return "Intake review pending."
    if result.get("ai_recommendation", result.get("recommendation")) in {"manual_review", "pend_for_review"}:
        return "Clinical reviewer needs to resolve missing or conflicting evidence."
    if case.status == "ready":
        return "Waiting for a reviewer decision."
    return "Waiting for intake or clinical review."


def display_external_id(case: Case) -> str | None:
    value = case.external_id
    if not value:
        return None
    # Only standalone workbench references may bypass the case-number mask.
    if re.fullmatch(r"CASE-SYN-\d{3}-[A-Z]|(?:PA|FAX)-\d{4,8}", value, re.I | re.ASCII):
        identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
        if not any(item.casefold() in value.casefold() for item in identifiers):
            return value
    return redact(case, value)


def case_summary(case: Case, *, result: dict[str, Any] | None = None) -> dict[str, Any]:
    result = result or {}
    service_code = redact(case, case.service_code) if case.service_code else None
    return {
        "id": case.id,
        "case_id": case.id,
        "external_id": display_external_id(case),
        "status": "partial" if case.status == "partially_approved" else case.status,
        "urgency": case.urgency,
        "received_at": utc(case.received_at),
        "due_at": utc(case.deadline_at),
        "service_code": service_code,
        "document_version": case.document_version,
        "reason": _reason(case, result),
    }


def field_projection(case: Case, result: dict[str, Any], principal: Principal) -> dict[str, Any]:
    field_names = REVIEW_FIELDS if principal.permits("review_documents") else INTAKE_FIELDS
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
    analysis_fields = result.get("extracted", {})
    combined = {**case.extracted, **analysis_fields}
    combined.setdefault("member_id", case.member_id)
    combined.setdefault("provider_id", case.provider_id)
    combined.setdefault("urgency", case.urgency)
    output = {}
    for name, value in combined.items():
        if name not in field_names:
            continue
        if isinstance(value, dict) and "value" in value:
            confidence = value.get("confidence")
            value = value["value"]
        else:
            confidence = None
        projected = "[redacted]" if name in DIRECT_FIELDS and value else sanitized_value(
            value, identifiers, case.received_at,
        )
        output[name] = {
            "value": projected, "confidence": confidence if isinstance(confidence, (int, float)) else None,
        }
    return output


def can_preview_fax(principal: Principal, case: Case) -> bool:
    return principal.role == "intake" and case.status not in FINAL_STATUSES and demo_fax_preview_enabled()


def _exchanges(db: Session, case: Case, principal: Principal) -> tuple[list[dict[str, Any]], bool]:
    query = select(InformationRequest).where(InformationRequest.case_id == case.id)
    if principal.role == "provider":
        query = query.where(InformationRequest.sent_at.is_not(None))
    exchanges = []
    clinical_draft_pending = False
    for row in db.scalars(query.order_by(InformationRequest.document_version.desc())):
        if not row.sent_at and (row.document_version != case.document_version
                                or case.status in FINAL_STATUSES | {"awaiting_second_review"}):
            continue
        if principal.role == "intake" and not row.sent_at and row.clinical:
            clinical_draft_pending = True
            continue
        item = {
            "id": row.id, "revision": row.revision, "document_version": row.document_version,
            "message": "" if principal.role == "intake" and row.sent_at else row.message,
            "requires_pdf": row.requires_pdf, "due_at": utc(row.due_at),
            "sent_at": utc(row.sent_at) if row.sent_at else None,
            "answered_at": utc(row.answered_at) if row.answered_at else None,
            "pdf_received": row.document_id is not None,
        }
        if principal.role != "intake":
            item["response"] = row.response
        if principal.permits("review_documents"):
            item.update(sent_by=row.sent_by, document_id=row.document_id)
        exchanges.append(item)
    return exchanges, clinical_draft_pending


def case_detail(db: Session, case: Case, principal: Principal) -> dict[str, Any]:
    analysis = active_analysis(db, case)
    result = analysis.result if analysis else {}
    summary = case_summary(case, result=result)
    summary["information_requests"], pending = _exchanges(db, case, principal)
    if principal.role == "intake":
        summary["clinical_draft_pending"] = pending
        summary["duplicate_candidates"] = [
            other.id for other, _ in content_match.existing(db, case)
            if (utc(other.received_at), other.id) < (utc(case.received_at), case.id)
        ]
    summary["information_request_suggestions"] = request_suggestions(db, case, result, principal)
    if principal.role == "provider":
        # Candidate gaps and unsent drafts are internal until staff issue a request.
        summary["information_request_fields"] = []
        summary["missing_fields"] = []
        if case.status == "pended_info":
            summary["reason"] = "Respond to the information request."
        return summary
    if principal.permits("retry_analysis"):
        state = "completed" if analysis else db.scalar(select(Job.status).where(
            Job.case_id == case.id, Job.document_version == case.document_version,
        ))
        if state in {"queued", "running", "failed", "completed"}:
            summary["analysis_status"] = state
        summary["can_retry_analysis"] = state == "failed" and case.status == "needs_review"
    missing = [field for field in case.missing_fields if field in VISIBLE_GAPS]
    if "applicable_policy" in missing and principal.role in {"intake", "nurse", "physician"}:
        summary["policy_diagnostic"] = _policy_diagnostic(db, case, result)
    # OCR can flag an unreadable packet as missing. Only a confirmed absence
    # of documents is actionable by the provider without staff verification.
    review = []
    request = []
    if case.status not in FINAL_STATUSES | {"pended_info", "awaiting_second_review"}:
        review = missing
        if DOCUMENT_FIELDS.intersection(missing):
            has_document = db.scalar(select(Document.id).where(Document.case_id == case.id).limit(1))
            if has_document is None:
                review = [field for field in missing if field not in DOCUMENT_FIELDS]
                request = ["attachments"]
                summary["reason"] = "Supporting documents needed."
    summary["information_request_fields"] = request
    summary["missing_fields"] = missing
    summary["intake_review_fields"] = review
    summary["fields"] = field_projection(case, result, principal)
    preview = can_preview_fax(principal, case)
    documents = db.execute(select(Document.id, Document.version, Document.kind).where(Document.case_id == case.id).order_by(
        Document.created_at, Document.id,
    )).all()
    summary["documents"] = [
        {"id": doc.id, "name": f"Clinical document {index}", "version": doc.version,
         **({"fax_preview": True} if preview and doc.kind == "fax" else {})}
        for index, doc in enumerate(documents, start=1)
    ]
    if not principal.permits("review_documents"):
        return summary
    records = db.scalars(select(Audit).where(
        Audit.case_id == case.id, Audit.action.in_({"submit", "intake", "intake_fax", "intake_json", "add_document",
                                                  "information_request", "information_response",
                                                  "analysis", "clinical_analysis", "decision",
                                                  "decision_recorded", "decision_finalized"}),
    ).order_by(Audit.created_at.desc()).limit(20)).all()
    decisions = db.scalars(select(Decision).where(Decision.case_id == case.id).order_by(
        Decision.created_at.desc(), Decision.id,
    )).all()
    final = next((decision for decision in decisions if decision.confirmed), None)
    decisions_by_id = {decision.id: decision for decision in decisions}
    history = []
    for record in records:
        event = {"event": record.action, "at": utc(record.created_at),
                 "outcome": record.outcome, "actor": record.actor_id}
        if record.action in {"decision", "decision_recorded", "decision_finalized"}:
            decision = decisions_by_id.get(record.details.get("decision_id"))
            if decision and decision.reason:
                event["reason"] = redact(case, decision.reason)
        history.append(event)
    policy = result.get("policy") or {}
    recommendation = result.get("ai_recommendation", result.get("recommendation"))
    summary.update(
        ai_recommendation="pend_for_review" if recommendation == "manual_review" else recommendation,
        policy_id=policy.get("id") or (redact(case, case.policy_id) if case.policy_id else None),
        policy_version=policy.get("version"),
        criteria=criteria_projection(case, result),
        final_decision=("partial" if final.outcome == "partially_approved" else final.outcome) if final else None,
        second_review_pending=case.status == "awaiting_second_review",
        history=history,
    )
    return summary
