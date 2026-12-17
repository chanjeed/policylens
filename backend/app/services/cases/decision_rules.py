"""Validate reviewer sign-off and record the evidence for a decision."""

import json
import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.constants import FINAL_STATUSES, REVIEW_OUTCOMES
from ...core.errors import WorkflowError
from app.database.models import Analysis, Case, Decision, Document, FeedbackCandidate, InformationRequest
from ..audit import audit
from ..auth import demo_accounts_enabled
from .common import require_no_pending_request


def current_analysis(db: Session, case: Case) -> Analysis | None:
    """A signature must never use evidence from an earlier document version."""
    return db.scalar(select(Analysis).where(
        Analysis.case_id == case.id, Analysis.document_version == case.document_version,
    ))


def validate_reviewer_and_outcome(reviewer_role: str, outcome: str) -> str:
    if reviewer_role == "nurse" and outcome == "approved":
        return outcome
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


# Synthetic per-request amounts, never used outside demo mode.
DEMO_SERVICE_COSTS = {
    "SYN-SVC-001": 1_500, "SYN-SVC-002": 3_000,
    "SYN-SVC-003": 25_000,  # Total knee arthroplasty
    "SYN-SVC-004": 900, "SYN-SVC-005": 1_200,
    "SYN-SVC-006": 800, "SYN-SVC-007": 600,
    "SYN-SVC-008": 2_500, "SYN-SVC-009": 500,
    "SYN-SVC-010": 300, "SYN-SVC-011": 1_600,
    "SYN-SVC-012": 40_000,  # Spinal fusion
    "SYN-SVC-013": 350, "SYN-SVC-014": 450,
    "SYN-SVC-015": 700, "SYN-SVC-016": 300,
    "SYN-SVC-017": 250, "SYN-SVC-018": 200,
    "SYN-SVC-019": 150, "SYN-SVC-020": 750,
}


def _estimated_cost(case: Case) -> int:
    raw_costs = os.getenv("POLICYLENS_SERVICE_COSTS")
    configured_costs = DEMO_SERVICE_COSTS if demo_accounts_enabled() else {}
    if raw_costs is not None:
        configured_costs = json.loads(raw_costs)
    configured_cost = configured_costs.get(case.service_code)
    # A provider's submitted estimate can raise scrutiny, never lower the configured amount.
    return max(case.estimated_cost or 0, configured_cost or 0)


def review_cost(case: Case) -> tuple[int, int]:
    """Return the effective estimate and the inclusive second-review threshold in USD."""
    return _estimated_cost(case), int(os.getenv("POLICYLENS_HIGH_COST_THRESHOLD", "10000"))


def _requires_second_review(case: Case) -> bool:
    cost, threshold = review_cost(case)
    return cost >= threshold


def _verified_citations(db: Session, case: Case, result: dict) -> bool:
    """Only accept quotations traceable to this case's retained analysis pages."""
    documents = set(db.scalars(select(Document.id).where(
        Document.case_id == case.id, Document.version <= case.document_version,
    )))
    pages = {}
    for page in result.get("pages") or []:
        if (isinstance(page, dict) and isinstance(page.get("document_id"), str)
                and page["document_id"] in documents and type(page.get("page")) is int
                and page["page"] > 0 and isinstance(page.get("text"), str)):
            pages[page["document_id"], page["page"]] = " ".join(page["text"].split()).casefold()
    for item in result["criteria"]:
        citation = item.get("citation")
        if not isinstance(citation, dict):
            return False
        document, number = citation.get("document_id"), citation.get("page")
        excerpt = citation.get("excerpt")
        if not isinstance(document, str) or type(number) is not int or not isinstance(excerpt, str):
            return False
        quote = " ".join(excerpt.split()).casefold()
        if len(quote) < 12 or "[redacted]" in quote or quote not in pages.get((document, number), ""):
            return False
    return True


def nurse_approval_blocker(db: Session, case: Case, reviewer_id: str, result: dict) -> str | None:
    """Shared by case detail and the locked sign-off transaction."""
    if reviewer_id in case.intake_editor_ids:
        return "You edited this case at intake. Another reviewer must sign."
    if case.status == "pended_info" or db.scalar(select(InformationRequest.id).where(
        InformationRequest.case_id == case.id, InformationRequest.sent_at.is_not(None),
        InformationRequest.answered_at.is_(None),
    ).limit(1)):
        return "Wait for the outstanding information request to be resolved."
    if case.merged_into or not result:
        return "The current case version is not ready for nurse approval."
    if case.missing_fields or result.get("missing_fields") != [] or result.get("review_flags") != []:
        return "Resolve missing information and review flags before approval."
    if (case.status != "ready" or result.get("recommendation") != "approve"
            or result.get("ai_recommendation", "approve") != "approve"):
        return "Nurse approval requires a ready case with an approval recommendation."
    criteria = result.get("criteria")
    if not isinstance(criteria, list) or not criteria or not all(
        isinstance(item, dict) and item.get("criterion_id") and item.get("result") == "met"
        and item.get("status", "met") == "met" for item in criteria
    ):
        return "Every criterion must be met for nurse approval."
    if not _verified_citations(db, case, result):
        return "Each criterion needs a verifiable citation from the case documents."
    if _estimated_cost(case) <= 0:
        return "A physician must review cases without a known cost."
    if _requires_second_review(case) or db.scalar(select(Decision.id).where(Decision.case_id == case.id).limit(1)):
        return "A physician must handle cases requiring a second review."
    return None


def save_decision(
    db: Session, *, case_id: str, reviewer_id: str, reviewer_role: str, outcome: str,
    reason: str | None, document_version: int, confirmed: bool,
    analysis: Analysis | None, feedback_code: str | None,
) -> Decision:
    """Flush the signature so its ID is available to the audit event in the same transaction."""
    decision = Decision(
        case_id=case_id, reviewer_id=reviewer_id, reviewer_role=reviewer_role,
        outcome=outcome, reason=reason, document_version=document_version, confirmed=confirmed,
        feedback_code=feedback_code, analysis_id=analysis.id if analysis else None,
        signed_recommendation=_snapshot(analysis),
    )
    db.add(decision)
    db.flush()
    if confirmed and feedback_code:
        db.add(FeedbackCandidate(decision_id=decision.id))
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
            **({"feedback_code": decision.feedback_code} if decision.feedback_code else {}),
            **_decision_evidence(analysis),
        },
    )


def _snapshot(analysis: Analysis | None) -> str:
    if analysis is None:
        return "no_analysis"
    value = analysis.result.get("ai_recommendation", analysis.result.get("recommendation"))
    if value in ("approved", "approve"):
        return "approve"
    return value if value in ("manual_review", "pend_for_review") else "unknown"
