"""Compare the worker's saved library edition with the receipt-date catalog."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import WorkflowError
from app.core.time import utc
from app.database.models import Case, Decision
from app.services.audit import audit
from app.services.cases.analysis_jobs import queue_analysis
from app.services.cases.common import locked_case
from app.services.cases.decision_rules import current_analysis
from app.services.policies.library import applied_edition, published_policies
from app.services.policies.match import DEFAULT_PLAN, select_policy, service_code_for_match
from app.services.policies.search import effective_policies


def policy_change(db: Session, case: Case, result: dict) -> dict | None:
    previous = applied_edition(db, result)
    missing = not result.get("policy") and "applicable_policy" in result.get("missing_fields", [])
    if not previous and not missing:
        return None
    effective = effective_policies(
        published_policies(db), case.plan_id or DEFAULT_PLAN, utc(case.received_at).isoformat(),
    )
    current, code = select_policy(
        tuple(effective), service_code=service_code_for_match(case.service_code, result.get("extracted") or {}),
        policy_id=case.policy_id,
    )
    if missing and not current:
        return None
    if previous and current and current.record_id == previous.id:
        return None
    return {
        "reason": "new_match" if missing else ("edition_changed" if current else code),
        "previous_status": previous.status if previous else None,
        "current": {
            "record_id": current.record_id, "id": current.id, "version": current.version,
            "title": current.title, "effective_date": current.effective_date.isoformat(),
        } if current else None,
    }


def can_reanalyze(db: Session, case: Case, change: dict) -> bool:
    return bool(
        change["current"] and case.status in {"ready", "needs_review", "in_review"}
        and not case.merged_into
        and not db.scalar(select(Decision.id).where(Decision.case_id == case.id))
    )


def reanalyze(db: Session, *, case_id: str, document_version: int, policy_record_id: str,
              actor_id: str, actor_role: str) -> int:
    case = locked_case(db, case_id)
    if case.document_version != document_version:
        raise WorkflowError(409, "stale_document_version")
    analysis = current_analysis(db, case)
    change = policy_change(db, case, analysis.result) if analysis else None
    if not change or not can_reanalyze(db, case, change) or change["current"]["record_id"] != policy_record_id:
        raise WorkflowError(409, "policy_reanalysis_unavailable")
    case.document_version += 1
    queue_analysis(db, case)
    audit(db, actor_id=actor_id, actor_role=actor_role, action="analysis", outcome="policy_reanalysis",
          case_id=case.id, details={"previous_document_version": document_version,
                                    "document_version": case.document_version,
                                    "policy_version_id": policy_record_id})
    return case.document_version
