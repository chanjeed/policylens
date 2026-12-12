"""Role-scoped projections of review records and citations."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .api_auth import Principal
from .models import Analysis, Audit, Case, Decision, Document
from .privacy import known_identifiers, sanitize_text, sanitized_value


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


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def redact(case: Case, text: str) -> str:
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
    return sanitize_text(text, identifiers, reference_date=case.received_at)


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
    if case.missing_fields:
        return "Waiting for required intake information."
    if case.status == "analyzing":
        return "Clinical evidence analysis is in progress."
    if result.get("ai_recommendation", result.get("recommendation")) in {"manual_review", "pend_for_review"}:
        return "Clinical reviewer needs to resolve missing or conflicting evidence."
    if case.status == "received":
        return "Waiting for document processing."
    if case.status == "ready":
        return "Waiting for a reviewer decision."
    return "Waiting for intake or clinical review."


def case_summary(case: Case, *, result: dict[str, Any] | None = None) -> dict[str, Any]:
    result = result or {}
    service_code = redact(case, case.service_code) if case.service_code else None
    return {
        "id": case.id,
        "case_id": case.id,
        "external_id": redact(case, case.external_id) if case.external_id else None,
        "status": "partial" if case.status == "partially_approved" else case.status,
        "urgency": case.urgency,
        "received_at": utc(case.received_at),
        "due_at": utc(case.deadline_at),
        "service_code": service_code,
        "document_version": case.document_version,
        "reason": _reason(case, result),
    }


def _field_projection(case: Case, result: dict[str, Any], principal: Principal) -> dict[str, Any]:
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


def case_detail(db: Session, case: Case, principal: Principal) -> dict[str, Any]:
    analysis = active_analysis(db, case)
    result = analysis.result if analysis else {}
    summary = case_summary(case, result=result)
    summary["missing_fields"] = [
        str(field) for field in case.missing_fields if field in REVIEW_FIELDS | {
            "attachment", "attachments", "documents", "applicable_policy",
        }
    ]
    if principal.role == "provider":
        return summary
    summary["fields"] = _field_projection(case, result, principal)
    documents = db.execute(select(Document.id, Document.version).where(Document.case_id == case.id).order_by(
        Document.created_at, Document.id,
    )).all()
    summary["documents"] = [
        {"id": doc.id, "name": f"Clinical document {index}", "version": doc.version}
        for index, doc in enumerate(documents, start=1)
    ]
    if not principal.permits("review_documents"):
        return summary
    records = db.scalars(select(Audit).where(
        Audit.case_id == case.id, Audit.action.in_({"submit", "intake", "intake_fax", "intake_json", "add_document",
                                                  "analysis", "clinical_analysis", "decision",
                                                  "decision_recorded", "decision_finalized"}),
    ).order_by(Audit.created_at.desc()).limit(20)).all()
    decisions = db.scalars(select(Decision).where(Decision.case_id == case.id).order_by(
        Decision.created_at.desc(), Decision.id,
    )).all()
    final = next((decision for decision in decisions if decision.confirmed), None)
    policy = result.get("policy") or {}
    recommendation = result.get("ai_recommendation", result.get("recommendation"))
    summary.update(
        ai_recommendation="pend_for_review" if recommendation == "manual_review" else recommendation,
        policy_id=policy.get("id") or (redact(case, case.policy_id) if case.policy_id else None),
        policy_version=policy.get("version"),
        criteria=criteria_projection(case, result),
        final_decision=("partial" if final.outcome == "partially_approved" else final.outcome) if final else None,
        second_review_pending=case.status == "awaiting_second_review",
        history=[{"event": record.action, "at": utc(record.created_at), "outcome": record.outcome} for record in records],
    )
    return summary
