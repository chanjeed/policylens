"""Validate reviewer sign-off and record the evidence for a decision."""

import json
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.constants import FINAL_STATUSES, REVIEW_OUTCOMES
from ...core.errors import WorkflowError
from app.database.models import Analysis, Case, Decision
from ..audit import audit
from .common import require_no_pending_request


def current_analysis(db: Session, case: Case) -> Analysis | None:
    """A signature must never use evidence from an earlier document version."""
    return db.scalar(select(Analysis).where(
        Analysis.case_id == case.id, Analysis.document_version == case.document_version,
    ))


def validate_reviewer_and_outcome(reviewer_role: str, outcome: str) -> str:
    if reviewer_role not in {"physician", "physician_reviewer"}:
        raise WorkflowError(403, "physician_required")
    outcome = {"partial": "partially_approved", "partial_approval": "partially_approved"}.get(outcome, outcome)
    if outcome not in REVIEW_OUTCOMES:
        raise WorkflowError(422, "invalid_decision")
    return outcome


def require_signable_case(case: Case, reviewer_id: str, document_version: int) -> None:
    require_no_pending_request(case)
    if reviewer_id in case.intake_editor_ids:
        raise WorkflowError(403, "intake_editor_cannot_sign")
    if document_version != case.document_version:
        raise WorkflowError(409, "stale_document_version")
    if case.status in FINAL_STATUSES:
        raise WorkflowError(409, "case_already_decided")


def validate_reason(reason: str | None, matches_recommendation: bool) -> str | None:
    """Only an approval matching the recommendation may omit the reason."""
    reason = reason.strip() if reason else None
    if not matches_recommendation and not reason:
        raise WorkflowError(422, "decision_reason_required")
    if reason and (len(reason) > 4000 or len(reason) < 8):
        raise WorkflowError(422, "decision_reason_length")
    return reason


def check_signatures(db: Session, case: Case, reviewer_id: str, outcome: str) -> bool:
    """A second signature must come from another reviewer and agree with the first."""
    signatures = list(db.scalars(select(Decision).where(
        Decision.case_id == case.id, Decision.document_version == case.document_version,
    )))
    if any(row.reviewer_id == reviewer_id for row in signatures):
        raise WorkflowError(409, "distinct_second_reviewer_required")
    if signatures and any(row.outcome != outcome for row in signatures):
        raise WorkflowError(409, "second_review_outcome_conflict")
    requires_second = _requires_second_review(case) or bool(signatures)
    return not requires_second or bool(signatures)


def _requires_second_review(case: Case) -> bool:
    threshold = int(os.getenv("POLICYLENS_HIGH_COST_THRESHOLD", "10000"))
    configured_costs = json.loads(os.getenv("POLICYLENS_SERVICE_COSTS", "{}"))
    configured_cost = configured_costs.get(case.service_code)
    # A provider's submitted estimate can raise scrutiny, never lower the configured amount.
    estimated = max(case.estimated_cost or 0, configured_cost or 0)
    return estimated >= threshold


def save_decision(
    db: Session, *, case_id: str, reviewer_id: str, reviewer_role: str, outcome: str,
    reason: str | None, document_version: int, confirmed: bool,
) -> Decision:
    """Flush the signature so its ID is available to the audit event in the same transaction."""
    decision = Decision(
        case_id=case_id, reviewer_id=reviewer_id, reviewer_role=reviewer_role,
        outcome=outcome, reason=reason, document_version=document_version, confirmed=confirmed,
    )
    db.add(decision)
    db.flush()
    return decision


def _decision_evidence(analysis: Analysis | None) -> dict:
    if analysis is None:
        return {"analysis": None}
    policy = analysis.result.get("policy") or {}
    evidence = []
    for criterion in analysis.result.get("criteria", []):
        citation = criterion.get("citation")
        if citation:
            evidence.append({
                "criterion_id": criterion.get("criterion_id"),
                "document_id": citation.get("document_id"),
                "page": citation.get("page"),
            })
    return {
        "analysis": analysis.id, "policy_id": policy.get("id"),
        "policy_version": policy.get("version"), "citations": evidence,
    }


def audit_decision(
    db: Session, case: Case, decision: Decision, analysis: Analysis | None, matches_recommendation: bool,
) -> None:
    audit(
        db, actor_id=decision.reviewer_id, actor_role=decision.reviewer_role, action="decision", case_id=case.id,
        outcome=case.status,
        details={
            "decision_id": decision.id, "document_version": decision.document_version,
            "reason_recorded": bool(decision.reason), "overrides_recommendation": not matches_recommendation,
            **_decision_evidence(analysis),
        },
    )
