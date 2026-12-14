"""Visible intake and clinical fields for each role."""

from typing import Any

from app.services.auth import Principal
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
