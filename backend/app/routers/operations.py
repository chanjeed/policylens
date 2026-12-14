"""System administrator view of the local processing pipeline."""

from fastapi import APIRouter

from app.dependencies.access import Authenticated, Database, deny
from app.services.operations import Operations, snapshot

router = APIRouter(tags=["Operations"])


@router.get("/api/operations")
def operations(db: Database, principal: Authenticated) -> Operations:
    if principal.role != "systemadmin":
        deny(db, principal, "operations_access", "permission_required")
    return snapshot(db)
