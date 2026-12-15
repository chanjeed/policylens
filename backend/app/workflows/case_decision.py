"""Record reviewer sign-off against the current case and document version."""

from sqlalchemy.orm import Session

from app.core.errors import WorkflowError
from app.database.models import Decision
from app.services.cases.common import locked_case
from app.services.cases.decision_rules import (
    audit_decision, check_signatures, current_analysis, require_signable_case,
    nurse_approval_blocker, save_decision, validate_reason, validate_reviewer_and_outcome,
)


def decide(
    db: Session, *, case_id: str, reviewer_id: str, reviewer_role: str,
    outcome: str, reason: str | None, document_version: int, feedback_code: str | None = None,
) -> Decision:
    """Only a confirmed signature finalizes the case."""
    outcome = validate_reviewer_and_outcome(reviewer_role, outcome)
    case = locked_case(db, case_id)
    require_signable_case(case, reviewer_id, document_version)

    analysis = current_analysis(db, case)
    if reviewer_role == "nurse":
        if case.status == "awaiting_second_review" or feedback_code is not None:
            raise WorkflowError(403, "physician_required")
        if nurse_approval_blocker(db, case, reviewer_id, analysis.result if analysis else {}):
            raise WorkflowError(403, "nurse_approval_blocked")
    recommendation = analysis.result.get("recommendation") if analysis else None
    matches_recommendation = outcome == "approved" and recommendation in {"approved", "approve"}
    reason = validate_reason(reason, matches_recommendation)
    confirmed = check_signatures(db, case, reviewer_id, outcome)

    case.status = outcome if confirmed else "awaiting_second_review"
    decision = save_decision(
        db, case_id=case.id, reviewer_id=reviewer_id, reviewer_role=reviewer_role,
        outcome=outcome, reason=reason, document_version=document_version, confirmed=confirmed,
        analysis=analysis, feedback_code=feedback_code,
    )
    audit_decision(db, case, decision, analysis, matches_recommendation)
    return decision
