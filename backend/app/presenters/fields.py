"""Visible intake and clinical fields for each role."""

from typing import Any

from app.services.auth import Principal
from app.services.analysis.review import field_threshold
from app.database.models import Case
from ..privacy import known_identifiers, sanitized_value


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


def urgency_review(case: Case, reading: object, has_fax: bool) -> str | None:
    """Keep the scheduling default separate from a verified urgency."""
    if case.urgency == "expedited" or case.extracted.get("urgency"):
        return None
    if isinstance(reading, dict) and reading.get("value"):
        value = reading["value"]
        if (reading.get("confidence") or 0) < field_threshold("urgency", value):
            return "possible_expedited" if value in ("urgent", "expedited") else "needs_review"
        return None
    if has_fax:
        return "pending" if case.status in ("received", "analyzing") else "not_detected"
    return None


def field_projection(case: Case, result: dict[str, Any], principal: Principal) -> dict[str, Any]:
    field_names = REVIEW_FIELDS if principal.permits("review_documents") else INTAKE_FIELDS
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
    analysis_fields = result.get("extracted", {})
    combined = {**case.extracted, **analysis_fields}
    if principal.role == "intake" and case.plan_id:
        combined.setdefault("plan_id", case.plan_id)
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
        if value is not None and isinstance(confidence, (int, float)) and confidence < field_threshold(name, value):
            output[name]["needs_review"] = True
    return output
