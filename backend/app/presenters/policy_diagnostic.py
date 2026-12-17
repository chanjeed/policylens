"""Guidance for cases with an unresolved policy match."""

import re

from sqlalchemy.orm import Session

from app.database.models import Case
from app.services.policies.library import published_policies
from app.services.policies.match import DEFAULT_PLAN, select_policy, service_code_for_match
from app.services.policies.search import effective_policies
from ..privacy import known_identifiers, sanitize_text
from .common import utc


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


def policy_diagnostic(db: Session, case: Case, result: dict) -> dict:
    """Explain a current catalog lookup without changing the saved review."""
    received_date = utc(case.received_at).date().isoformat()
    plan_id = case.plan_id or DEFAULT_PLAN
    extracted = result.get("extracted", {})
    service_code = service_code_for_match(case.service_code, {**case.extracted, **extracted})
    if not case.plan_id and "unverified_fax_plan" in result.get("review_flags", []):
        return {
            "code": "missing_plan", "plan_id": None, "service_code": None, "received_date": received_date,
            "message": "The fax plan ID could not be verified. Policy matching is on hold.",
            "next_step": "Have Intake confirm the plan ID against the original fax and save it.",
        }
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
