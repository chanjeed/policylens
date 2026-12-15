"""Read saved synthetic evaluation results without invoking an evaluator."""

from collections import Counter

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Case, Decision, FeedbackCandidate, QualityRun


class FeedbackStats(BaseModel):
    total: int
    matrix: list[dict]
    reasons: dict[str, int]
    candidates: dict[str, int]


def feedback_stats(db: Session) -> FeedbackStats:
    # The first signature of a two-person review is never a final outcome.
    columns = (Decision.signed_recommendation, Decision.outcome, Decision.feedback_code,
               FeedbackCandidate.status)
    grouped = db.execute(
        select(*columns, func.count()).select_from(Decision)
        .join(Case, Case.id == Decision.case_id)
        .outerjoin(FeedbackCandidate, FeedbackCandidate.decision_id == Decision.id)
        .where(Decision.confirmed.is_(True), Decision.document_version == Case.document_version)
        .group_by(*columns)
    )
    pairs, reasons, candidates = Counter(), Counter(), Counter()
    for recommendation, outcome, reason, status, count in grouped:
        pairs[recommendation or "legacy", outcome] += count
        reasons[reason or "unclassified"] += count
        if status:
            candidates[status] += count
    return FeedbackStats(
        total=sum(pairs.values()), reasons=dict(reasons), candidates=dict(candidates),
        matrix=[{"recommendation": rec, "outcome": outcome, "count": count}
                for (rec, outcome), count in sorted(pairs.items())],
    )


class QualityHistory(BaseModel):
    history: list[dict]
    selected: dict | None
    comparison: dict | None
    feedback: FeedbackStats


def quality_history(db: Session, run_id: str | None) -> QualityHistory:
    rows = db.scalars(
        select(QualityRun).order_by(QualityRun.evaluated_at.desc(), QualityRun.run_id.desc()).limit(20)
    ).all()
    selected = db.get(QualityRun, run_id) if run_id else next(iter(rows), None)
    return QualityHistory(
        history=[row.summary for row in rows],
        selected=selected.summary if selected else None,
        comparison=selected.comparison if selected else None,
        feedback=feedback_stats(db),
    )
