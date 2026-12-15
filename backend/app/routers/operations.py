"""System administrator view of the local processing pipeline."""

from enum import IntEnum

from fastapi import APIRouter

from app.services.ai_usage import Usage, usage

from app.dependencies.access import Authenticated, Database, deny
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
