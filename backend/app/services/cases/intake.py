"""Record portal, FHIR and fax submissions and correct intake data."""

from datetime import timedelta
from hashlib import sha256
import json
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.services.cases import content_match
from ...core.constants import FINAL_STATUSES, URGENCY_HOURS
from ...core.errors import WorkflowError
from ...core.time import utc
from app.services.documents.validation import MAX_PORTAL_DOCUMENTS, document_identity, portal_document, safe_filename
from app.database.models import Case, Document, Submission, now
from ..audit import audit
from .analysis_jobs import queue_analysis
from .common import locked_case, require_no_pending_request
from .documents import refresh_missing_fields, store_document, validate_document


def _text(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit or any(ord(char) < 32 for char in value):
        raise WorkflowError(422, "invalid_intake_value")
    return value.strip() or None


def _intake_details(payload: dict) -> dict:
    urgency = payload.get("urgency", "standard")
    if not isinstance(urgency, str) or urgency not in URGENCY_HOURS:
        raise WorkflowError(422, "invalid_urgency")
    diagnoses = payload.get("diagnosis_codes", [])
    if not isinstance(diagnoses, list) or len(diagnoses) > 32:
        raise WorkflowError(422, "invalid_diagnosis_codes")
    estimated_cost = payload.get("estimated_cost")
    if estimated_cost is not None and (type(estimated_cost) is not int or not 0 <= estimated_cost < 2**31):
        raise WorkflowError(422, "invalid_estimated_cost")
    return {
        "member_id": _text(payload.get("member_id"), 128),
        "provider_npi": _text(payload.get("provider_npi"), 24),
        "service_code": _text(payload.get("service_code"), 64),
        "plan_id": _text(payload.get("plan_id"), 96),
        "policy_id": _text(payload.get("policy_id"), 96),
        "estimated_cost": estimated_cost,
        "urgency": urgency,
        "service_date": _text(payload.get("service_date"), 32),
        "diagnosis_codes": [code for value in diagnoses if (code := _text(value, 24))],
    }


def _portal_documents(payload: dict) -> list[tuple[str, bytes]]:
    records = payload.get("documents", [])
    if not isinstance(records, list) or len(records) > MAX_PORTAL_DOCUMENTS:
        raise WorkflowError(422, "invalid_portal_documents")
    documents = []
    try:
        for record in records:
            if not isinstance(record, dict):
                raise ValueError("invalid_portal_document")
            name = record.get("filename")
            content = record.get("content_base64")
            if not isinstance(name, str) or not isinstance(content, str):
                raise ValueError("invalid_portal_document")
            documents.append(portal_document(name, content))
    except ValueError as error:
        raise WorkflowError(422, str(error)) from error
    return documents


def intake_json(
    db: Session, *, provider_id: str, actor_id: str, payload: dict, actor_role: str = "intake",
    channel: Literal["portal", "fhir"] = "portal",
) -> Case:
    external_id = _text(payload.get("external_id", payload.get("case_id")), 128)
    submission_id = _text(payload.get("submission_id"), 128)
    details = _intake_details(payload)
    for key in ("requested_units", "encounter_id"):
        if payload.get(key) is not None:
            details[key] = payload[key]
    documents = _portal_documents(payload)
    message = {"external_id": external_id, **details, "files": [document_identity(data) for _, data in documents]}
    digest = sha256(json.dumps(message, sort_keys=True).encode()).hexdigest()
    return _intake(
        db, provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, channel=channel,
        external_id=external_id, request_key=submission_id or digest, digest=digest,
        details=details, documents=documents,
    )


def intake_fax(
    db: Session, *, provider_id: str, actor_id: str, filename: str, data: bytes,
    external_id: str | None = None, urgency: str = "standard", actor_role: str = "intake",
) -> Case:
    external_id = _text(external_id, 128)
    digest = validate_document(data)
    details = _intake_details({"urgency": urgency})
    request_digest = sha256(f"{digest}||{urgency}".encode()).hexdigest()
    return _intake(
        db, provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, channel="fax",
        external_id=external_id, request_key=digest, digest=request_digest,
        details=details, documents=[(safe_filename(filename), data)],
    )


def _intake(
    db: Session, *, provider_id: str, actor_id: str, actor_role: str, channel: str,
    external_id: str | None, request_key: str, digest: str,
    details: dict, documents: list[tuple[str, bytes]],
) -> Case:
    content_match.serialize(db, provider_id)
    for attempt in range(2):
        try:
            with db.begin_nested():
                return _record_intake(
                    db, provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, channel=channel,
                    external_id=external_id, request_key=request_key, digest=digest,
                    details=details, documents=documents,
                )
        except IntegrityError:
            if attempt:
                raise WorkflowError(409, "concurrent_submission") from None
    raise AssertionError("intake retry state")


def _record_intake(
    db: Session, *, provider_id: str, actor_id: str, actor_role: str, channel: str,
    external_id: str | None, request_key: str, digest: str, details: dict,
    documents: list[tuple[str, bytes]],
) -> Case:
    prior = db.scalar(select(Submission).where(
        Submission.provider_id == provider_id, Submission.channel == channel,
        Submission.request_key == request_key,
    ))
    if prior:
        case = locked_case(db, prior.case_id)
        if prior.request_digest != digest:
            # Earlier FAX receipts included the display reference in their digest.
            legacy = sha256(f"{request_key}|{case.external_id or ''}|{details['urgency']}".encode()).hexdigest()
            if channel != "fax" or prior.request_digest != legacy:
                raise WorkflowError(409, "submission_key_reused")
        audit(db, actor_id=actor_id, actor_role=actor_role, action="submit", case_id=case.id, outcome="retry")
        return case

    case = None
    if channel != "fax":
        matches = content_match.candidates(
            db, provider_id, details, {validate_document(data) for _, data in documents}, lock=True,
        )
        if len(matches) == 1 and matches[0][1]:
            case = matches[0][0]
    is_new = case is None
    if case is None:
        received = now()
        # The legacy display reference is unique. Retain reused references on each submission.
        reused = external_id and db.scalar(select(Case.id).where(
            Case.provider_id == provider_id, Case.external_id == external_id,
        ))
        case = Case(
            provider_id=provider_id, external_id=None if reused else external_id, received_at=received,
            deadline_at=received + timedelta(hours=URGENCY_HOURS[details["urgency"]]),
            urgency=details["urgency"], extracted={}, missing_fields=[],
            document_version=1, intake_editor_ids=[actor_id],
        )
        db.add(case)
        db.flush()

    metadata_changed = False
    new_documents = []
    require_no_pending_request(case)
    if case.status not in FINAL_STATUSES:
        metadata_changed = _merge_metadata(case, details, channel)
        stored_digests = set(db.scalars(select(Document.sha256).where(Document.case_id == case.id)))
        for name, content in documents:
            doc_digest = validate_document(content)
            if doc_digest not in stored_digests:
                new_documents.append((name, content, doc_digest))
                stored_digests.add(doc_digest)
        if is_new or metadata_changed or new_documents:
            if not is_new:
                case.document_version += 1
            case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
            for name, content, doc_digest in new_documents:
                store_document(db, case, name, content, doc_digest, kind=channel)
            refresh_missing_fields(db, case)
            queue_analysis(db, case)
    elif documents:
        stored_digests = set(db.scalars(select(Document.sha256).where(Document.case_id == case.id)))
        if any(validate_document(content) not in stored_digests for _, content in documents):
            raise WorkflowError(409, "case_already_decided")

    submission = Submission(
        case_id=case.id, provider_id=provider_id, channel=channel,
        request_key=request_key, request_digest=digest, external_id=external_id,
    )
    db.add(submission)
    db.flush()
    audit(
        db, actor_id=actor_id, actor_role=actor_role, action="submit", case_id=case.id,
        outcome="received" if is_new else "associated",
        details={"channel": channel, "submission_id": submission.id, "version": case.document_version},
    )
    return case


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
        case.deadline_at = utc(case.received_at) + timedelta(hours=URGENCY_HOURS["expedited"])
        changed = True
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


def correct_intake(db: Session, *, case_id: str, actor_id: str, corrections: dict) -> Case:
    allowed = {"member_id", "provider_npi", "service_code", "service_date", "diagnosis_codes", "urgency"}
    if not corrections or corrections.keys() - allowed:
        raise WorkflowError(422, "invalid_intake_correction")
    details = _intake_details(corrections)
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
        corrected = {"value": value, "confidence": 1.0, "source": "intake_review"}
        if extracted.get(field) != corrected:
            extracted[field] = corrected
            changed.append(field)
    if not changed:
        return case

    for field in ("member_id", "service_code", "urgency"):
        if field in changed:
            old = getattr(case, field)
            setattr(case, field, details[field])
            if field == "service_code" and old != details[field]:
                case.policy_id = None
            elif field == "urgency":
                case.deadline_at = utc(case.received_at) + timedelta(hours=URGENCY_HOURS[case.urgency])
    case.extracted = extracted
    case.document_version += 1
    case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
    refresh_missing_fields(db, case)
    queue_analysis(db, case)
    audit(
        db, actor_id=actor_id, actor_role="intake", action="intake_correction", case_id=case.id,
        outcome="accepted", details={"fields": sorted(changed), "version": case.document_version},
    )
    return case
