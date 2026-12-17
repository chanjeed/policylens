"""Match receipts, persist submission changes and validate intake corrections."""

from datetime import datetime, timedelta
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import FINAL_STATUSES, URGENCY_HOURS
from app.core.errors import WorkflowError
from app.core.time import utc
from app.database.models import Case, Document, Submission, now
from app.services.audit import audit
from . import content_match
from .common import locked_case, require_no_pending_request
from .documents import refresh_missing_fields, store_document, validate_document
from .intake_validation import IntakeRequest, intake_details


def record_receipt(db: Session, case: Case, request: IntakeRequest, *, is_new: bool) -> None:
    submission = Submission(
        case_id=case.id, provider_id=request.provider_id, channel=request.channel,
        request_key=request.request_key, request_digest=request.digest, external_id=request.external_id,
    )
    db.add(submission)
    db.flush()
    audit(
        db, actor_id=request.actor_id, actor_role=request.actor_role, action="submit", case_id=case.id,
        outcome="received" if is_new else "associated",
        details={"channel": request.channel, "submission_id": submission.id, "version": case.document_version},
    )


def replay_submission(db: Session, request: IntakeRequest) -> Case | None:
    prior = db.scalar(select(Submission).where(
        Submission.provider_id == request.provider_id, Submission.channel == request.channel,
        Submission.request_key == request.request_key,
    ))
    if not prior:
        return None

    case = locked_case(db, prior.case_id)
    if prior.request_digest != request.digest:
        # Earlier FAX receipts included the display reference in their digest.
        legacy = f"{request.request_key}|{case.external_id or ''}|{request.details['urgency']}"
        if request.channel != "fax" or prior.request_digest != sha256(legacy.encode()).hexdigest():
            raise WorkflowError(409, "submission_key_reused")
    audit(db, actor_id=request.actor_id, actor_role=request.actor_role, action="submit",
          case_id=case.id, outcome="retry")
    return case


def matching_case(db: Session, request: IntakeRequest) -> Case | None:
    if request.channel == "fax":
        # The worker reconciles faxes after extracting the fields needed for matching.
        return None
    hashes = {validate_document(data) for _, data in request.documents}
    matches = content_match.candidates(db, request.provider_id, request.details, hashes, lock=True)
    return content_match.automatic_match(matches)


def _deadline(received_at: datetime, urgency: str) -> datetime:
    """An expedited submission shortens the window from the original receipt."""
    return utc(received_at) + timedelta(hours=URGENCY_HOURS[urgency])


def create_case(db: Session, request: IntakeRequest) -> Case:
    received = now()
    # The legacy display reference is unique. Retain reused references on each submission.
    reused = request.external_id and db.scalar(select(Case.id).where(
        Case.provider_id == request.provider_id, Case.external_id == request.external_id,
    ))
    urgency = request.details["urgency"]
    case = Case(
        provider_id=request.provider_id, external_id=None if reused else request.external_id,
        received_at=received, deadline_at=_deadline(received, urgency),
        urgency=urgency, extracted={}, missing_fields=[],
        document_version=1, intake_editor_ids=[request.actor_id],
    )
    db.add(case)
    db.flush()
    return case


def apply_submission(db: Session, case: Case, request: IntakeRequest, *, is_new: bool) -> bool:
    """Apply changes and return whether the case needs analysis."""
    if case.status in FINAL_STATUSES:
        if request.documents:
            stored = _stored_digests(db, case)
            if any(validate_document(content) not in stored for _, content in request.documents):
                raise WorkflowError(409, "case_already_decided")
        return False

    metadata_changed = _merge_metadata(case, request.details, request.channel)
    new_documents = _new_documents(db, case, request.documents)
    if not (is_new or metadata_changed or new_documents):
        return False

    if not is_new:
        case.document_version += 1
    case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {request.actor_id})
    for name, content, digest in new_documents:
        store_document(db, case, name, content, digest, kind=request.channel)
    refresh_missing_fields(db, case)
    return True


def _stored_digests(db: Session, case: Case) -> set[str]:
    return set(db.scalars(select(Document.sha256).where(Document.case_id == case.id)))


def _new_documents(
    db: Session, case: Case, documents: list[tuple[str, bytes]],
) -> list[tuple[str, bytes, str]]:
    """Ignore documents already on file or repeated within the same submission."""
    stored = _stored_digests(db, case)
    new_documents = []
    for name, content in documents:
        digest = validate_document(content)
        if digest not in stored:
            new_documents.append((name, content, digest))
            stored.add(digest)
    return new_documents


def _merge_metadata(case: Case, details: dict, channel: str) -> bool:
    for field in ("member_id", "service_code", "plan_id"):
        current = getattr(case, field)
        proposed = details[field]
        if field == "service_code" and current and proposed and current.upper() == proposed.upper():
            continue
        if current and proposed and current != proposed:
            raise WorkflowError(409, "request_identity_conflict")

    changed = False
    for field in ("member_id", "service_code", "plan_id", "policy_id"):
        proposed = details[field]
        if proposed and not getattr(case, field):
            setattr(case, field, proposed)
            changed = True
    incoming_cost = details["estimated_cost"]
    if incoming_cost is not None and (case.estimated_cost is None or incoming_cost > case.estimated_cost):
        case.estimated_cost = incoming_cost
        changed = True
    if case.urgency != "expedited" and details["urgency"] == "expedited":
        case.urgency = "expedited"
        case.deadline_at = _deadline(case.received_at, case.urgency)
        changed = True
    extracted_changed = _merge_extracted_fields(case, details, channel)
    return changed or extracted_changed


def _merge_extracted_fields(case: Case, details: dict, channel: str) -> bool:
    """Fill missing values and record the source of any urgency escalation."""
    changed = False
    extracted = dict(case.extracted)
    for field in ("member_id", "provider_npi", "service_code", "service_date", "diagnosis_codes",
                  "requested_units", "encounter_id"):
        if details.get(field) and not extracted.get(field):
            extracted[field] = {"value": details[field], "confidence": 1.0, "source": channel}
            changed = True
    previous_urgency = extracted.get("urgency")
    if isinstance(previous_urgency, dict):
        previous_urgency = previous_urgency.get("value")
    if (channel in {"portal", "fhir"} or case.urgency == "expedited") and previous_urgency != case.urgency:
        extracted["urgency"] = {"value": case.urgency, "confidence": 1.0, "source": channel}
        changed = True
    case.extracted = extracted
    return changed


def apply_corrections(db: Session, case_id: str, corrections: dict) -> tuple[Case, list[str]]:
    """Validate corrections and update the affected fields before a new analysis."""
    allowed = {"member_id", "provider_npi", "plan_id", "service_code", "service_date", "diagnosis_codes", "urgency"}
    if not corrections or corrections.keys() - allowed:
        raise WorkflowError(422, "invalid_intake_correction")
    details = intake_details(corrections)
    if any(not details[field] for field in corrections):
        raise WorkflowError(422, "empty_intake_correction")

    case = locked_case(db, case_id)
    require_no_pending_request(case)
    if case.status in FINAL_STATUSES:
        raise WorkflowError(409, "case_already_decided")
    if corrections.get("urgency") == "standard" and case.urgency == "expedited":
        raise WorkflowError(409, "expedited_deadline_cannot_be_extended")

    extracted = dict(case.extracted)
    changed = []
    for field in corrections:
        value = details[field]
        if field == "plan_id" and case.plan_id == value:
            continue
        corrected = {"value": value, "confidence": 1.0, "source": "intake_review"}
        if extracted.get(field) != corrected:
            extracted[field] = corrected
            changed.append(field)
    if not changed:
        return case, changed

    for field in ("member_id", "plan_id", "service_code", "urgency"):
        if field in changed:
            old = getattr(case, field)
            setattr(case, field, details[field])
            if field in {"plan_id", "service_code"} and old != details[field]:
                case.policy_id = None
            elif field == "urgency":
                case.deadline_at = _deadline(case.received_at, case.urgency)
    case.extracted = extracted
    return case, changed
