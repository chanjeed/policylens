"""System administrator view of the local processing pipeline."""

from enum import IntEnum
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from app.dependencies.access import Authenticated, Database, deny
from app.services.ai_quality import QualityHistory, quality_history
from app.services import deepeval_jobs
from app.services.ai_usage import Usage, usage
from app.services.operations import Operations, snapshot
from app.services.quality_evaluation import EvaluationStatus, Settings, evaluation
from app.services.retrieval_quality import RetrievalQuality, retrieval_quality
from .shared import PageSize

router = APIRouter(tags=["Operations"])


@router.get("/api/operations/quality/retrieval")
def retrieval_benchmark(db: Database, principal: Authenticated) -> RetrievalQuality:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return retrieval_quality()


@router.get("/api/operations/quality/deepeval")
def deepeval_history(
    db: Database, principal: Authenticated, page: int = Query(1, ge=1),
    page_size: PageSize = PageSize.TEN,
) -> deepeval_jobs.History:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return deepeval_jobs.history(db, page, page_size)


@router.post("/api/operations/quality/deepeval", status_code=202)
def start_deepeval(request: deepeval_jobs.Start, db: Database, principal: Authenticated) -> deepeval_jobs.Run:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return deepeval_jobs.start(db, request)


@router.get("/api/operations")
def operations(db: Database, principal: Authenticated) -> Operations:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return snapshot(db)


class Period(IntEnum):
    day = 1
    week = 7
    month = 30


@router.get("/api/operations/usage")
def ai_usage(db: Database, principal: Authenticated, days: Period = Period.day) -> Usage:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return usage(db, days.value)


@router.get("/api/operations/quality")
def ai_quality(db: Database, principal: Authenticated, run_id: UUID | None = None) -> QualityHistory:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    result = quality_history(db, str(run_id) if run_id else None)
    if run_id and result.selected is None:
        raise HTTPException(404, "quality_run_not_found")
    return result


class StartEvaluation(Settings):
    confirmed_paid_model: str | None = None


@router.get("/api/operations/quality/job")
def evaluation_status(db: Database, principal: Authenticated) -> EvaluationStatus:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return evaluation.snapshot()


@router.post("/api/operations/quality/job", status_code=202)
def start_evaluation(request: StartEvaluation, db: Database, principal: Authenticated) -> EvaluationStatus:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    model = evaluation.snapshot().external_model
    if model is not None and (not model or request.confirmed_paid_model != model):
        raise HTTPException(409, "evaluation_cost_confirmation_required")
    status = evaluation.start(Settings(**request.model_dump(exclude={"confirmed_paid_model"})))
    if status is None:
        raise HTTPException(409, "evaluation_in_progress")
    status.external_model = model
    return status


@router.post("/api/operations/quality/job/{job_id}/stop", status_code=202)
def stop_evaluation(job_id: UUID, db: Database, principal: Authenticated) -> EvaluationStatus:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    status = evaluation.stop(job_id)
    if status is None:
        raise HTTPException(409, "evaluation_not_running")
    return status
