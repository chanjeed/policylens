"""System administrator view of the local processing pipeline."""

from enum import IntEnum
from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.dependencies.access import Authenticated, Database, deny
from app.services.ai_quality import QualityHistory, quality_history
from app.services.ai_usage import Usage, usage
from app.services.operations import Operations, snapshot

router = APIRouter(tags=["Operations"])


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
