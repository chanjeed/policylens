"""Policy selection shared by analysis and the internal case detail view."""

from app.services.policies.search import Policy

DEFAULT_PLAN = "DEMO-HEALTH"


def service_code_for_match(code: str | None, extracted: dict) -> str | None:
    value = code or extracted.get("service_code")
    if isinstance(value, dict):
        value = value.get("value")
    return value if isinstance(value, str) and value.strip() else None


def select_policy(
    effective: tuple[Policy, ...], *, service_code: str | None, service_type: str | None = None,
    policy_id: str | None = None, policy_version: str | None = None,
) -> tuple[Policy | None, str]:
    """Require a unique effective edition for this service.

    The caller has filtered by plan and date. Apply the requested policy ID
    before its version so reviewers see the first unmet constraint.
    """
    if not service_code:
        return None, "missing_service"
    if not effective:
        return None, "no_effective_edition"
    candidates = [policy for policy in effective if policy.matches_service(service_code, service_type)]
    if not candidates:
        return None, "no_service_match"
    if policy_id:
        candidates = [policy for policy in candidates if policy.id.casefold() == policy_id.casefold()]
        if not candidates:
            return None, "policy_id_mismatch"
    if policy_version:
        candidates = [policy for policy in candidates if policy.version == policy_version]
        if not candidates:
            return None, "policy_version_mismatch"
    if len(candidates) != 1:
        return None, "multiple_matches"
    return candidates[0], "matched"
