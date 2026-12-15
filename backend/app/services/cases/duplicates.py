"""Merge matching cases or mark them as separate receipts."""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.services.cases import content_match
from ...core.constants import URGENCY_HOURS
from ...core.errors import WorkflowError
from ...core.time import utc
from app.database.models import Case, Document, Submission
from ..audit import audit
from .analysis_jobs import queue_analysis
from .common import locked_case
from .documents import refresh_missing_fields


def _merge_cases(db: Session, source: Case, target: Case, actor: str, role: str) -> Case:
    # Keep the oldest receipt. Preserve the old ID for links and historical analysis.
    target, source = sorted((target, source), key=lambda c: (utc(c.received_at), c.id))
    target.document_version += 1
    target.intake_editor_ids = sorted(set(target.intake_editor_ids + source.intake_editor_ids)
                                      | ({actor} if role == "intake" else set()))
    target.separate_from = sorted(set((source.separate_from or []) + (target.separate_from or [])))
    for key in ("plan_id", "policy_id"):
        if not getattr(target, key):
            setattr(target, key, getattr(source, key))
    target.extracted = {**source.extracted, **target.extracted}
    if source.estimated_cost is not None:
        target.estimated_cost = max(target.estimated_cost or 0, source.estimated_cost)
    if source.urgency == "expedited":
        target.urgency = "expedited"
        target.extracted = {**target.extracted, "urgency": source.extracted.get("urgency") or {
            "value": "expedited", "confidence": 1.0, "source": "merged_receipt",
        }}
    target.deadline_at = min(utc(target.deadline_at), utc(source.deadline_at),
                             utc(target.received_at) + timedelta(hours=URGENCY_HOURS[target.urgency]))
    known = set(db.scalars(select(Document.sha256).where(Document.case_id == target.id)))
    for doc in db.scalars(select(Document).where(Document.case_id == source.id)):
        if doc.sha256 not in known:
            doc.case_id, doc.version = target.id, target.document_version
    db.execute(update(Submission).where(Submission.case_id == source.id).values(case_id=target.id))
    source.status, source.merged_into = "merged", target.id
    db.flush()
    refresh_missing_fields(db, target)
    queue_analysis(db, target)
    for item, peer in ((source, target), (target, source)):
        audit(db, actor_id=actor, actor_role=role, action="duplicate", outcome="merged",
              case_id=item.id, details={"other_case_id": peer.id, "canonical_id": target.id})
    return target


def reconcile_fax(db: Session, case: Case) -> None:
    if not db.scalar(select(Submission.id).where(
        Submission.case_id == case.id, Submission.channel == "fax",
    ).limit(1)):
        return
    matches = content_match.existing(db, case, lock=True)
    target = content_match.automatic_match(matches)
    if target is not None:
        _merge_cases(db, case, target, "analysis-worker", "system")


def resolve_duplicate(db: Session, case: Case, candidate_id: str, decision: str, actor: str) -> Case:
    content_match.serialize(db, case.provider_id)
    case = locked_case(db, case.id)
    for other, _ in content_match.existing(db, case, lock=True):
        if other.id != candidate_id or (utc(other.received_at), other.id) >= (utc(case.received_at), case.id):
            continue
        if decision == "merge":
            return _merge_cases(db, case, other, actor, "intake")
        case.separate_from = [*(case.separate_from or []), other.id]
        audit(db, actor_id=actor, actor_role="intake", action="duplicate", outcome="separate",
              case_id=case.id, details={"other_case_id": other.id})
        return case
    raise WorkflowError(409, "duplicate_candidate_changed")
