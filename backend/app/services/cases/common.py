"""Shared case locking and pending-request checks."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import WorkflowError
from app.database.models import Case


def locked_case(db: Session, case_id: str) -> Case:
    case = db.scalar(
        select(Case).where(Case.id == case_id).with_for_update().execution_options(populate_existing=True)
    )
    if not case:
        raise WorkflowError(404, "case_not_found")
    if case.merged_into:
        raise WorkflowError(409, "case_merged")
    return case


def require_no_pending_request(case: Case) -> None:
    if case.status == "pended_info":
        raise WorkflowError(409, "information_response_pending")
