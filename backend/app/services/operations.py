"""Aggregate operational evidence without returning cases or raw audit details."""

from datetime import datetime, timedelta
from typing import Literal

import httpx
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.constants import FINAL_STATUSES
from app.core.time import utc
from app.database.models import Analysis, Audit, Case, Job, now
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient


class JobCounts(BaseModel):
    queued: int
    running: int
    failed: int
    completed: int


class Incident(BaseModel):
    at: datetime
    action: str
    code: str
    outcome: str


class Operations(BaseModel):
    generated_at: datetime
    worker: Literal["active", "stalled", "unknown"]
    ollama: Literal["online", "unreachable"]
    cases_24h: int
    success_rate: float | None
    avg_analysis_seconds: float | None
    jobs: JobCounts
    overdue: int
    due_24h: int
    needs_review: int
    trend: list[int]
    errors: list[Incident]


def ollama_online() -> bool:
    # The next poll repeats this inexpensive check. Never start an inference.
    try:
        response = httpx.get(f"{OllamaClient().url}/api/version", timeout=1.5, trust_env=False)
        response.raise_for_status()
        data = response.json()
        return isinstance(data, dict) and isinstance(data.get("version"), str) and bool(data["version"])
    except (AnalysisUnavailable, httpx.HTTPError, httpx.InvalidURL, ValueError):
        return False


def recent_errors(db: Session, start: datetime, end: datetime) -> list[Incident]:
    errors = db.execute(
        select(Audit.created_at, Audit.action, Audit.outcome, Audit.details["code"].as_string())
        .where(
            Audit.created_at.between(start, end),
            or_(
                and_(Audit.action == "analysis", Audit.outcome.in_(["failed", "retry_scheduled"])),
                and_(Audit.action == "model_call", Audit.outcome == "failed"),
                and_(Audit.action == "policy_index", Audit.outcome == "retrying"),
                and_(Audit.action == "policy_extract", Audit.outcome.in_([
                    "suggestions_timeout", "unreadable_pdf", "suggestions_unavailable", "ocr_unavailable",
                ])),
            ),
        ).order_by(Audit.created_at.desc(), Audit.id.desc()).limit(5)
    )
    result = []
    for at, action, outcome, code in errors:
        if action == "policy_extract":
            code, outcome = outcome, "failed"
        elif action == "analysis":
            code = "analysis_retry_limit" if code == "analysis_retry_limit" else "analysis_unavailable"
        elif action == "model_call":
            code = "model_call_failed"
        else:
            code = "index_retry"
        result.append(Incident(at=utc(at), action=action, code=code, outcome=outcome))
    return result


def snapshot(db: Session) -> Operations:
    online = ollama_online()
    end = now()
    day = timedelta(days=1)
    start = end - day
    open_case = Case.status.not_in(FINAL_STATUSES | {"withdrawn", "partial"})
    received, overdue, due, review = db.execute(
        select(
            func.count().filter(Case.received_at.between(start, end)),
            func.count().filter(open_case, Case.deadline_at <= end),
            func.count().filter(open_case, Case.deadline_at > end, Case.deadline_at <= end + day),
            func.count().filter(Case.status == "needs_review"),
        ).where(Case.merged_into.is_(None))
    ).one()
    counts = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    earliest_lease = db.scalar(select(func.min(Job.lease_until)).where(Job.status == "running"))
    worker = "unknown"
    if earliest_lease:
        worker = "stalled" if utc(earliest_lease) <= end else "active"
    elif counts.get("queued"):
        waiting_since = db.scalar(select(func.min(Job.available_at)).where(Job.status == "queued"))
        if waiting_since and utc(waiting_since) <= end - timedelta(minutes=10):
            worker = "stalled"

    completed, failed = db.execute(
        select(
            func.count().filter(Audit.outcome == "completed"),
            func.count().filter(Audit.outcome == "failed"),
        ).where(Audit.action == "analysis", Audit.created_at.between(start, end))
    ).one()
    trend = [0] * 24
    elapsed = 0.0
    # Analysis is immutable per document version. Job creation includes queue time and retries.
    for queued_at, finished_at in db.execute(
        select(Job.created_at, Analysis.created_at)
        .join(Analysis, and_(Analysis.case_id == Job.case_id, Analysis.document_version == Job.document_version))
        .where(Analysis.created_at.between(start, end))
    ):
        finished = utc(finished_at)
        trend[min(23, (finished - start) // timedelta(hours=1))] += 1
        elapsed += (finished - utc(queued_at)).total_seconds()
    total = sum(trend)
    return Operations(
        generated_at=end, worker=worker, ollama="online" if online else "unreachable",
        cases_24h=received, overdue=overdue, due_24h=due, needs_review=review,
        jobs=JobCounts(**{name: counts.get(name, 0) for name in JobCounts.model_fields}),
        success_rate=round(100 * completed / (completed + failed), 1) if completed + failed else None,
        avg_analysis_seconds=round(elapsed / total, 2) if total else None,
        trend=trend, errors=recent_errors(db, start, end),
    )
