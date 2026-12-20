"""Role-scoped case summaries and details."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.cases import content_match
from app.services.cases.policy_change import can_reanalyze, policy_change
from app.services.cases.decision_rules import nurse_approval_blocker, review_cost
from app.services.patient_context import patient_context
from app.services.auth import Principal, demo_fax_preview_enabled
from app.database.models import Case, Document, Job
from ..privacy import known_identifiers
from app.services.information_requests.suggestions import MANUAL_POLICY_CHECK, request_suggestions
from .common import FINAL_STATUSES, redact, utc
from .fields import DOCUMENT_FIELDS, VISIBLE_GAPS, field_projection, urgency_review
from .information_requests import exchanges
from .policy_diagnostic import policy_diagnostic
from .review import active_analysis, review_projection


def _reason(case: Case, result: dict[str, Any]) -> str:
    if case.status == "withdrawn":
        return "Request withdrawn. No further action is needed."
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
        "case_number": case.case_number,
        "external_id": display_external_id(case),
        "status": "partial" if case.status == "partially_approved" else case.status,
        "urgency": case.urgency,
        "received_at": utc(case.received_at),
        "due_at": utc(case.deadline_at),
        "service_code": service_code,
        "document_version": case.document_version,
        "reason": _reason(case, result),
    }


def can_preview_fax(principal: Principal, case: Case) -> bool:
    return principal.role == "intake" and case.status not in FINAL_STATUSES and demo_fax_preview_enabled()


def case_detail(db: Session, case: Case, principal: Principal) -> dict[str, Any]:
    analysis = active_analysis(db, case)
    result = analysis.result if analysis else {}
    summary = case_summary(case, result=result)
    summary["information_requests"], pending = exchanges(db, case, principal)
    if principal.role == "intake":
        summary["clinical_draft_pending"] = pending
        candidates = {
            other.id: other.case_number for other, _ in content_match.existing(db, case)
            if (utc(other.received_at), other.id) < (utc(case.received_at), case.id)
        }
        summary["duplicate_candidates"] = list(candidates)
        summary["duplicate_case_numbers"] = candidates
    summary["information_request_suggestions"] = request_suggestions(db, case, result, principal)
    if principal.role == "provider":
        # Candidate gaps and unsent drafts are internal until staff issue a request.
        summary["estimated_cost"] = case.estimated_cost
        summary["information_request_fields"] = []
        summary["missing_fields"] = []
        if case.status == "pended_info":
            summary["reason"] = "Respond to the information request."
        return summary
    cost, threshold = review_cost(case)
    summary["estimated_cost"] = cost or None
    if case.status not in FINAL_STATUSES | {"merged"}:
        if cost >= threshold:
            summary["second_review"] = {"threshold": threshold, "reason": "high_cost"}
        elif case.status == "awaiting_second_review":
            # A first signature still requires a second if the configured threshold changes.
            summary["second_review"] = {"threshold": threshold, "reason": "first_signature"}
    summary["assigned_to"] = case.assigned_to
    if principal.permits("retry_analysis"):
        state = "completed" if analysis else db.scalar(select(Job.status).where(
            Job.case_id == case.id, Job.document_version == case.document_version,
        ))
        if state in {"queued", "running", "failed", "completed"}:
            summary["analysis_status"] = state
        summary["can_retry_analysis"] = state == "failed" and case.status == "needs_review"
    missing = [field for field in case.missing_fields if field in VISIBLE_GAPS]
    if "applicable_policy" in missing and principal.role in {"intake", "nurse", "physician"}:
        summary["policy_diagnostic"] = policy_diagnostic(db, case, result)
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
    verification = urgency_review(case, result.get("extracted", {}).get("urgency"),
                                  any(doc.kind == "fax" for doc in documents))
    if verification:
        summary["urgency_review"] = verification
        summary["fields"]["urgency"] = {
            "value": None, "confidence": summary["fields"]["urgency"]["confidence"],
            "needs_review": verification != "pending",
        }
    summary["documents"] = [
        {"id": doc.id, "name": f"Clinical document {index}", "version": doc.version,
         **({"fax_preview": True} if preview and doc.kind == "fax" else {})}
        for index, doc in enumerate(documents, start=1)
    ]
    if not principal.permits("review_documents"):
        return summary
    summary.update(review_projection(db, case, result, principal.account))
    if "local_model_fallback" in (result.get("review_flags") or []):
        summary["local_fallback"] = True
    change = policy_change(db, case, result)
    if change:
        allowed = principal.permits("retry_analysis") and can_reanalyze(db, case, change)
        if change["reason"] != "new_match" or allowed:
            summary["policy_change"] = {**change, "can_reanalyze": allowed}
        if change["reason"] == "new_match" and allowed:
            summary["information_request_suggestions"] = [
                item for item in summary["information_request_suggestions"]
                if item["label"] != MANUAL_POLICY_CHECK
            ]
    if principal.role == "nurse" and principal.permits("approve_clear"):
        summary["nurse_approval_blocker"] = nurse_approval_blocker(db, case, principal.account, result)
    context = patient_context(db, case, principal)
    if context is not None:
        summary["patient_context"] = context
    return summary
