"""Duplicate resolution, intake corrections, and identifier access."""

from fastapi import APIRouter

from app.core.errors import WorkflowError
from app.core.constants import FINAL_STATUSES
from app.presenters import redact
from app.schemas.review import CaseWithdrawal
from app.services.cases.common import locked_case
from app.services.cases import duplicates
from app.workflows import case_intake
from app.dependencies.access import Authenticated, Database, deny, record
from ..presenters import case_detail
from app.schemas import DuplicateDecision, IntakeCorrection
from .shared import parse_identifier, require_capability, require_case


router = APIRouter(prefix="/api/cases/{case_id}")


@router.post("/withdraw")
def withdraw_case(case_id: str, body: CaseWithdrawal, db: Database, principal: Authenticated) -> dict:
    """Permanently close an open request without recording a clinical decision."""
    item = require_case(db, principal, case_id, "withdraw")
    if principal.role not in {"provider", "intake"}:
        deny(db, principal, "withdraw", "permission_required", case_id=item.id)
    if principal.role == "intake" and not body.requester_confirmed:
        deny(db, principal, "withdraw", "requester_confirmation_required", status=422, case_id=item.id)
    if item.id != parse_identifier(case_id):
        deny(db, principal, "withdraw", "case_merged", status=409, case_id=item.id)
    try:
        item = locked_case(db, item.id)
    except WorkflowError as error:
        deny(db, principal, "withdraw", error.code, status=error.status_code, case_id=case_id)
    if principal.role == "provider" and item.provider_id != principal.provider_id:
        deny(db, principal, "withdraw", "case_not_found", status=404, case_id=item.id)
    if item.status in FINAL_STATUSES:
        deny(db, principal, "withdraw", "case_closed", status=409, case_id=item.id)
    details = {"previous_status": item.status, "reason": redact(item, body.reason)}
    if principal.role == "intake":
        details["requester_confirmed"] = True
    item.status = "withdrawn"
    record(db, principal, "withdraw", "allowed", case_id=item.id, details=details)
    return {"status": "withdrawn"}


@router.post("/duplicate")
def resolve_duplicate(case_id: str, body: DuplicateDecision, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "duplicate")
    if principal.role != "intake":
        deny(db, principal, "duplicate", "intake_role_required", case_id=item.id)
    if item.id != parse_identifier(case_id):
        deny(db, principal, "duplicate", "case_merged", status=409, case_id=item.id)
    try:
        item = duplicates.resolve_duplicate(db, item, body.candidate_id, body.decision, principal.account)
    except WorkflowError as error:
        deny(db, principal, "duplicate", error.code, status=error.status_code, case_id=case_id)
    db.commit()
    return case_detail(db, item, principal)


@router.patch("/intake-fields")
def correct_intake(case_id: str, body: IntakeCorrection, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "intake_correction")
    reference = item.id
    if principal.role != "intake":
        deny(db, principal, "intake_correction", "intake_role_required", case_id=reference)
    fields = body.model_dump(exclude_unset=True, exclude_none=True)
    if not fields:
        deny(db, principal, "intake_correction", "no_intake_corrections", status=422, case_id=reference)
    try:
        item = case_intake.correct_intake(db, case_id=reference, actor_id=principal.account, corrections=fields)
    except WorkflowError as error:
        deny(db, principal, "intake_correction", error.code, status=error.status_code, case_id=reference)
    db.commit()
    return case_detail(db, item, principal)


@router.get("/identifiers")
def case_identifiers(case_id: str, db: Database, principal: Authenticated) -> dict:
    item = require_case(db, principal, case_id, "unmask")
    require_capability(db, principal, "view_case_ids", "unmask", item.id)
    record(db, principal, "unmask", "allowed", case_id=item.id)
    return {"member_id": item.member_id, "provider_id": item.provider_id}
