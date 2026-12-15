"""Receive portal, FHIR and fax submissions, or correct an existing intake."""

from typing import Literal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import WorkflowError
from app.database.models import Case
from app.services.audit import audit
from app.services.cases import content_match
from app.services.cases.analysis_jobs import queue_analysis
from app.services.cases.common import require_no_pending_request
from app.services.cases.documents import refresh_missing_fields
from app.services.cases.intake_records import (
    apply_corrections, apply_submission, create_case, matching_case, record_receipt, replay_submission,
)
from app.services.cases.intake_validation import IntakeRequest, prepare_fax_request, prepare_json_request


def intake_json(
    db: Session, *, provider_id: str, actor_id: str, payload: dict, actor_role: str = "intake",
    channel: Literal["portal", "fhir"] = "portal",
) -> Case:
    """Portal and FHIR submissions share the same structured identity rules."""
    request = prepare_json_request(
        provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, channel=channel, payload=payload,
    )
    return _submit_intake(db, request)


def intake_fax(
    db: Session, *, provider_id: str, actor_id: str, filename: str, data: bytes,
    external_id: str | None = None, urgency: str = "standard", actor_role: str = "intake",
) -> Case:
    """A repeated fax is identified by PDF content, even if its reference changes."""
    request = prepare_fax_request(
        provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, filename=filename,
        data=data, external_id=external_id, urgency=urgency,
    )
    return _submit_intake(db, request)


def _submit_intake(db: Session, request: IntakeRequest) -> Case:
    """Serialize submissions per provider and retry a concurrent insert once."""
    content_match.serialize(db, request.provider_id)
    for attempt in range(2):
        try:
            with db.begin_nested():
                return _record_intake(db, request)
        except IntegrityError:
            if attempt:
                raise WorkflowError(409, "concurrent_submission") from None
    raise AssertionError("intake retry state")


def _record_intake(db: Session, request: IntakeRequest) -> Case:
    """A retry reuses the original receipt. A new submission can update an existing case."""
    prior = replay_submission(db, request)
    if prior is not None:
        return prior

    case = matching_case(db, request)
    is_new = case is None
    if case is None:
        case = create_case(db, request)

    require_no_pending_request(case)
    needs_analysis = apply_submission(db, case, request, is_new=is_new)
    if needs_analysis:
        queue_analysis(db, case)
    record_receipt(db, case, request, is_new=is_new)
    return case


def correct_intake(db: Session, *, case_id: str, actor_id: str, corrections: dict) -> Case:
    """Only changed fields trigger a new document version, analysis and audit entry."""
    case, changed = apply_corrections(db, case_id, corrections)
    if not changed:
        return case

    case.document_version += 1
    case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
    refresh_missing_fields(db, case)
    queue_analysis(db, case)
    audit(
        db, actor_id=actor_id, actor_role="intake", action="intake_correction", case_id=case.id,
        outcome="accepted", details={"fields": sorted(changed), "version": case.document_version},
    )
    return case
