"""Internal review aids. No model calls, state changes or automatic requests."""

from hashlib import sha256
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.auth import Principal, demo_accounts_enabled
from app.services.policies.match import DEFAULT_PLAN
from app.database.models import Audit, Case, Document
from app.services.policies.library import published_policies
from app.services.policies.search import Criterion, Policy, policy_candidates
from app.core.constants import FINAL_STATUSES

MANUAL_POLICY_CHECK = "Verify the applicable policy and review the submitted records manually."


def _item(kind: str, label: str, message: str = "", *, requires_pdf: bool = False,
          policy: Policy | None = None, rule: Criterion | None = None, source: str | None = None) -> dict:
    item = {
        "kind": kind, "label": label, "message": message, "requires_pdf": requires_pdf,
        **({"source": source} if source else {}),
        "policy_id": policy.id if policy else None, "policy_page": rule.page if rule else None,
        "criterion_id": rule.id if rule else None,
    }
    if message and kind != "internal":
        edition = [policy.version, policy.path] if policy else []
        item["suggestion_id"] = sha256(json.dumps([item, edition], sort_keys=True).encode()).hexdigest()
    return item


def _seeded_review(db: Session, case: Case, result: dict) -> bool:
    """Only the original, audited review-demo fixture can use pre-labelled findings."""
    if not (demo_accounts_enabled() and case.document_version == 1
            and result.get("fixture") == "CASE-SYN-001-E" and "model_calls" not in result
            and case.external_id == "MRI-1042" and case.provider_id == "provider-demo"
            and case.policy_id == "SYN-001" and case.plan_id == DEFAULT_PLAN
            and (result.get("policy") or {}).get("source") == "synthetic"):
        return False
    return db.scalar(select(Audit.id).where(
        Audit.case_id == case.id, Audit.actor_id == "review-demo", Audit.actor_role == "system",
        Audit.action == "demo_seed", Audit.outcome == "synthetic",
        Audit.details["reference"].as_string() == case.external_id,
    ).limit(1)) is not None


def request_suggestions(db: Session, case: Case, result: dict, principal: Principal) -> list[dict]:
    """Use only the current document version's analysis supplied by the presenter."""
    if case.status in FINAL_STATUSES | {"pended_info", "awaiting_second_review"}:
        return []
    clinical = principal.role in {"nurse", "physician"} and principal.permits("review_documents")
    if not clinical and principal.role != "intake":
        return []

    attached = db.scalar(select(Document.id).where(Document.case_id == case.id).limit(1)) is not None
    items = []
    if not attached and {"attachment", "attachments", "documents"}.intersection(case.missing_fields):
        items.append(_item(
            "administrative", "No supporting PDF attached",
            "Please provide the supporting records for this prior authorization request as a PDF.",
            requires_pdf=True, source="administrative",
        ))
    if not clinical:
        return items
    source = "policy"
    if attached:
        if not result:
            return [_item("internal", "Check analysis status and review the submitted files before requesting records.")]
        flags = set(result.get("review_flags", [])) - {"public_policy_review_required"}
        if flags or not result.get("pages") or "attachments" in result.get("missing_fields", []):
            return [_item("internal", "Check document readability and review flags before requesting records.")]
        source = "analysis" if result.get("model_calls") else "demo"
        if not result.get("criteria") or (source == "demo" and not _seeded_review(db, case, result)):
            return [_item("internal", MANUAL_POLICY_CHECK)]
    elif not items:
        return []

    plan_id = case.plan_id
    if not plan_id:
        if not (attached and demo_accounts_enabled() and (result.get("policy") or {}).get("plan_id") == DEFAULT_PLAN):
            return items + [_item("internal", "Verify the missing plan ID before selecting clinical records.")]
        plan_id = DEFAULT_PLAN
        items.append(_item("internal", f"Plan ID missing. Analysis used the demo plan {plan_id}. Verify the plan before sending."))
    matches = policy_candidates(
        plan_id=plan_id, service_code=case.service_code, received_at=case.received_at.isoformat(),
        policies=published_policies(db),
    )
    if case.policy_id:
        matches = [p for p in matches if p.id.casefold() == case.policy_id.casefold()]
    selected = result.get("policy") or {}
    if len(matches) != 1 or ((attached or selected) and (
        selected.get("id"), selected.get("version"), selected.get("path")
    ) != (matches[0].id, matches[0].version, matches[0].path)):
        return items + [_item("internal", "Confirm the applicable policy and edition before selecting documents.")]

    policy = matches[0]
    findings = {row["criterion_id"]: row for row in result.get("criteria", [])}
    seen = set()
    for rule in policy.criteria:
        finding = findings.get(rule.id, {})
        if attached:
            if finding.get("result") in {"met", "not_met"}:
                continue
            if finding.get("result") != "unclear" or finding.get("citation"):
                items.append(_item("internal", "Review this criterion and its evidence for ambiguity or conflict.",
                                   policy=policy, rule=rule))
                continue
        if not rule.required_documents:
            items.append(_item("internal", "Check the policy for acceptable evidence.", policy=policy, rule=rule))
        for raw in rule.required_documents:
            name = " ".join(raw.split())
            if not name or name.casefold() in seen:
                continue
            seen.add(name.casefold())
            message = (
                f"To complete our review, please send the {name}. "
                "If you already submitted it, please tell us the document name and page number."
                if attached else f"To complete our review, please send the {name} as a PDF."
            )
            items.append(_item("clinical", name, message, requires_pdf=not attached, policy=policy, rule=rule,
                               source=source))
    return items
