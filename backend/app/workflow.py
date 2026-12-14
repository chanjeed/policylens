"""Transactional workflow operations. Callers commit or roll back each operation."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from typing import Any, Literal

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import content_match
from .documents import MAX_PORTAL_DOCUMENTS, document_identity, portal_document, safe_filename
from .models import Analysis, Audit, Case, Decision, Document, InformationRequest, Job, Submission, now


FINAL_STATUSES = frozenset({"approved", "denied", "partially_approved"})
REVIEW_OUTCOMES = FINAL_STATUSES
URGENCY_HOURS = {"standard": 168, "expedited": 72}


class WorkflowError(ValueError):
    def __init__(self, status_code: int, code: str):
        super().__init__(code)
        self.status_code = status_code
        self.code = code


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def audit(
    db: Session, *, actor_id: str, actor_role: str, action: str, outcome: str,
    case_id: str | None = None, details: dict | None = None,
) -> Audit:
    entry = Audit(
        actor_id=actor_id, actor_role=actor_role, action=action, case_id=case_id,
        outcome=outcome, details=details or {},
    )
    db.add(entry)
    return entry


def _locked_case(db: Session, case_id: str) -> Case:
    case = db.scalar(
        select(Case).where(Case.id == case_id).with_for_update().execution_options(populate_existing=True)
    )
    if not case:
        raise WorkflowError(404, "case_not_found")
    if case.merged_into:
        raise WorkflowError(409, "case_merged")
    return case


def _require_no_pending_request(case: Case) -> None:
    if case.status == "pended_info":
        raise WorkflowError(409, "information_response_pending")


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
    digest = _validate_document(data)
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
        case = _locked_case(db, prior.case_id)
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
            db, provider_id, details, {_validate_document(data) for _, data in documents}, lock=True,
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
    _require_no_pending_request(case)
    if case.status not in FINAL_STATUSES:
        metadata_changed = _merge_metadata(case, details, channel)
        stored_digests = set(db.scalars(select(Document.sha256).where(Document.case_id == case.id)))
        for name, content in documents:
            doc_digest = _validate_document(content)
            if doc_digest not in stored_digests:
                new_documents.append((name, content, doc_digest))
                stored_digests.add(doc_digest)
        if is_new or metadata_changed or new_documents:
            if not is_new:
                case.document_version += 1
            case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
            for name, content, doc_digest in new_documents:
                _store_document(db, case, name, content, doc_digest, kind=channel)
            _refresh_missing_fields(db, case)
            _queue_analysis(db, case)
    elif documents:
        stored_digests = set(db.scalars(select(Document.sha256).where(Document.case_id == case.id)))
        if any(_validate_document(content) not in stored_digests for _, content in documents):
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


def _merge_cases(db: Session, source: Case, target: Case, actor: str, role: str) -> Case:
    # Keep the oldest receipt. Preserve the old ID for links and historical analysis.
    target, source = sorted((target, source), key=lambda c: (utc(c.received_at), c.id))
    target.document_version += 1
    target.intake_editor_ids = sorted(set(target.intake_editor_ids + source.intake_editor_ids)
                                      | ({actor} if role == "intake" else set()))
    target.separate_from = sorted(set((source.separate_from or []) + (target.separate_from or [])))
    for key in ("plan_id", "policy_id"):
        if not getattr(target, key):
            setattr(target, key, getattr(source, key))
    target.extracted = {**source.extracted, **target.extracted}
    if source.estimated_cost is not None:
        target.estimated_cost = max(target.estimated_cost or 0, source.estimated_cost)
    if source.urgency == "expedited":
        target.urgency = "expedited"
        target.extracted = {**target.extracted, "urgency": source.extracted.get("urgency") or {
            "value": "expedited", "confidence": 1.0, "source": "merged_receipt",
        }}
    target.deadline_at = min(utc(target.deadline_at), utc(source.deadline_at),
                             utc(target.received_at) + timedelta(hours=URGENCY_HOURS[target.urgency]))
    known = set(db.scalars(select(Document.sha256).where(Document.case_id == target.id)))
    for doc in db.scalars(select(Document).where(Document.case_id == source.id)):
        if doc.sha256 not in known:
            doc.case_id, doc.version = target.id, target.document_version
    db.execute(update(Submission).where(Submission.case_id == source.id).values(case_id=target.id))
    source.status, source.merged_into = "merged", target.id
    db.flush()
    _refresh_missing_fields(db, target)
    _queue_analysis(db, target)
    for item, peer in ((source, target), (target, source)):
        audit(db, actor_id=actor, actor_role=role, action="duplicate", outcome="merged",
              case_id=item.id, details={"other_case_id": peer.id, "canonical_id": target.id})
    return target


def reconcile_fax(db: Session, case: Case) -> None:
    if not db.scalar(select(Submission.id).where(
        Submission.case_id == case.id, Submission.channel == "fax",
    ).limit(1)):
        return
    matches = content_match.existing(db, case, lock=True)
    if len(matches) == 1 and matches[0][1]:
        _merge_cases(db, case, matches[0][0], "analysis-worker", "system")


def resolve_duplicate(db: Session, case: Case, candidate_id: str, decision: str, actor: str) -> Case:
    content_match.serialize(db, case.provider_id)
    case = _locked_case(db, case.id)
    for other, _ in content_match.existing(db, case, lock=True):
        if other.id != candidate_id or (utc(other.received_at), other.id) >= (utc(case.received_at), case.id):
            continue
        if decision == "merge":
            return _merge_cases(db, case, other, actor, "intake")
        case.separate_from = [*(case.separate_from or []), other.id]
        audit(db, actor_id=actor, actor_role="intake", action="duplicate", outcome="separate",
              case_id=case.id, details={"other_case_id": other.id})
        return case
    raise WorkflowError(409, "duplicate_candidate_changed")


def _validate_document(data: bytes) -> str:
    try:
        return document_identity(data)
    except ValueError as error:
        raise WorkflowError(422, str(error)) from error


def _store_document(
    db: Session, case: Case, filename: str, content: bytes, digest: str, *, kind: str = "attachment",
) -> Document:
    document = Document(
        case_id=case.id, filename=safe_filename(filename), data=content,
        kind=kind, sha256=digest, version=case.document_version,
    )
    db.add(document)
    return document


def _refresh_missing_fields(db: Session, case: Case) -> None:
    has_document = db.scalar(select(Document.id).where(Document.case_id == case.id).limit(1))
    missing = [
        field for field, value in (
            ("member_id", case.member_id), ("service_code", case.service_code),
            ("diagnosis_codes", case.extracted.get("diagnosis_codes")), ("attachments", has_document),
        ) if not value
    ]
    case.missing_fields = missing


def requeue_job(db: Session, job: Job, *, actor_id: str, actor_role: str) -> None:
    """Reset a locked, failed job without changing the case or its deadline."""
    job.status = "queued"
    job.lease_token = job.lease_until = job.error_code = None
    job.available_at = now()
    job.attempts = 0
    audit(db, actor_id=actor_id, actor_role=actor_role, action="analysis", case_id=job.case_id,
          outcome="requeued", details={"document_version": job.document_version})


def retry_analysis(db: Session, *, case_id: str, document_version: int, actor_id: str, actor_role: str) -> None:
    case = _locked_case(db, case_id)
    if case.document_version != document_version or case.status != "needs_review":
        raise WorkflowError(409, "analysis_retry_unavailable")
    job = db.scalar(select(Job).where(
        Job.case_id == case.id, Job.document_version == document_version, Job.status == "failed",
    ).with_for_update())
    if job is None or db.scalar(select(Analysis.id).where(
        Analysis.case_id == case.id, Analysis.document_version == document_version,
    )):
        raise WorkflowError(409, "analysis_retry_unavailable")
    requeue_job(db, job, actor_id=actor_id, actor_role=actor_role)


def _queue_analysis(db: Session, case: Case) -> None:
    case.status = "needs_review" if "attachments" in case.missing_fields else "received"
    db.add(Job(case_id=case.id, document_version=case.document_version))


def save_request(
    db: Session, *, case_id: str, actor_id: str, actor_role: str, message: str,
    due_at: datetime, requires_pdf: bool, document_version: int, revision: int, action: str,
    confirmed: bool = False,
) -> Case:
    clinical = actor_role in {"nurse", "physician"}
    if action not in {"save", "send"} or not (clinical or (action == "save" and actor_role == "intake")):
        raise WorkflowError(403, "permission_required")
    if action == "send" and confirmed is not True:
        raise WorkflowError(422, "review_required")
    case = _locked_case(db, case_id)
    if case.status not in {"received", "analyzing", "needs_review", "ready", "in_review"}:
        raise WorkflowError(409, "request_not_allowed")
    if case.document_version != document_version:
        raise WorkflowError(409, "stale_document_version")
    instant = now()
    if not instant < due_at <= utc(case.deadline_at):
        raise WorkflowError(422, "invalid_response_deadline")
    request = db.scalar(select(InformationRequest).where(
        InformationRequest.case_id == case.id, InformationRequest.document_version == document_version,
    ))
    if request and request.clinical and not clinical:
        raise WorkflowError(403, "permission_required")
    if revision != (request.revision if request else 0) or (request and request.sent_at):
        raise WorkflowError(409, "stale_request")
    if request is None:
        request = InformationRequest(case_id=case.id, document_version=document_version)
        db.add(request)
    request.clinical = clinical
    request.message = message
    request.requires_pdf = requires_pdf
    request.due_at = utc(due_at)
    if action == "send":
        request.sent_by = actor_id
        request.sent_at = instant
        case.status = "pended_info"
    db.flush()
    audit(db, actor_id=actor_id, actor_role=actor_role, case_id=case.id,
          action="information_request", outcome="sent" if action == "send" else "saved",
          details={"request_id": request.id, "version": document_version, "revision": request.revision,
                   "confirmed": action == "send" and confirmed})
    return case


def respond_to_request(
    db: Session, *, case_id: str, request_id: str, provider_id: str, actor_id: str,
    message: str, filename: str, data: bytes | None,
) -> Case:
    case = _locked_case(db, case_id)
    if case.provider_id != provider_id:
        raise WorkflowError(404, "case_not_found")
    request = db.scalar(select(InformationRequest).where(
        InformationRequest.case_id == case.id, InformationRequest.id == request_id,
        InformationRequest.sent_at.is_not(None),
    ))
    if request is None:
        raise WorkflowError(404, "request_not_found")
    if (case.status != "pended_info" or request.answered_at is not None
            or request.document_version != case.document_version):
        raise WorkflowError(409, "stale_request")
    if data is None and (request.requires_pdf or not message):
        raise WorkflowError(422, "response_pdf_required" if request.requires_pdf else "empty_response")
    if data is not None:
        digest = _validate_document(data)
        if db.scalar(select(Document.id).where(Document.case_id == case.id, Document.sha256 == digest)):
            raise WorkflowError(409, "duplicate_response_pdf")
    # A reply is a new evidence version even when it contains only a note for the reviewer.
    case.document_version += 1
    if data is not None:
        document = _store_document(db, case, filename, data, digest)
        db.flush()
        request.document_id = document.id
    request.response = message or None
    request.answered_at = now()
    case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
    _refresh_missing_fields(db, case)
    _queue_analysis(db, case)
    db.flush()
    audit(db, actor_id=actor_id, actor_role="provider", case_id=case.id,
          action="information_response", outcome="received",
          details={"request_id": request.id, "version": case.document_version, "document_id": request.document_id})
    return case


def add_document(
    db: Session, *, case_id: str, actor_id: str, filename: str, data: bytes,
    actor_role: str = "intake",
) -> Document:
    digest = _validate_document(data)
    case = _locked_case(db, case_id)
    _require_no_pending_request(case)
    duplicate = db.scalar(select(Document).where(Document.case_id == case.id, Document.sha256 == digest))
    if duplicate:
        return duplicate
    if case.status in FINAL_STATUSES:
        raise WorkflowError(409, "case_already_decided")
    case.document_version += 1
    if actor_role in {"intake", "intake_coordinator", "provider"}:
        case.intake_editor_ids = sorted(set(case.intake_editor_ids) | {actor_id})
    document = _store_document(db, case, filename, data, digest)
    _refresh_missing_fields(db, case)
    _queue_analysis(db, case)
    db.flush()
    audit(
        db, actor_id=actor_id, actor_role=actor_role, action="add_document", case_id=case.id,
        outcome="received", details={"document_id": document.id, "version": case.document_version},
    )
    return document


def correct_intake(db: Session, *, case_id: str, actor_id: str, corrections: dict) -> Case:
    allowed = {"member_id", "provider_npi", "service_code", "service_date", "diagnosis_codes", "urgency"}
    if not corrections or corrections.keys() - allowed:
        raise WorkflowError(422, "invalid_intake_correction")
    details = _intake_details(corrections)
    if any(not details[field] for field in corrections):
        raise WorkflowError(422, "empty_intake_correction")

    case = _locked_case(db, case_id)
    _require_no_pending_request(case)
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
    _refresh_missing_fields(db, case)
    _queue_analysis(db, case)
    audit(
        db, actor_id=actor_id, actor_role="intake", action="intake_correction", case_id=case.id,
        outcome="accepted", details={"fields": sorted(changed), "version": case.document_version},
    )
    return case


def _requires_second_review(case: Case) -> bool:
    threshold = int(os.getenv("POLICYLENS_HIGH_COST_THRESHOLD", "10000"))
    configured_costs = json.loads(os.getenv("POLICYLENS_SERVICE_COSTS", "{}"))
    configured_cost = configured_costs.get(case.service_code)
    # A provider's submitted estimate can raise scrutiny, never lower the configured amount.
    estimated = max(case.estimated_cost or 0, configured_cost or 0)
    return estimated >= threshold


def _decision_evidence(analysis: Analysis | None) -> dict:
    if analysis is None:
        return {"analysis": None}
    policy = analysis.result.get("policy") or {}
    evidence = []
    for criterion in analysis.result.get("criteria", []):
        citation = criterion.get("citation")
        if citation:
            evidence.append({
                "criterion_id": criterion.get("criterion_id"),
                "document_id": citation.get("document_id"),
                "page": citation.get("page"),
            })
    return {
        "analysis": analysis.id, "policy_id": policy.get("id"),
        "policy_version": policy.get("version"), "citations": evidence,
    }


def decide(
    db: Session, *, case_id: str, reviewer_id: str, reviewer_role: str,
    outcome: str, reason: str | None, document_version: int,
) -> Decision:
    if reviewer_role not in {"physician", "physician_reviewer"}:
        raise WorkflowError(403, "physician_required")
    outcome = {"partial": "partially_approved", "partial_approval": "partially_approved"}.get(outcome, outcome)
    if outcome not in REVIEW_OUTCOMES:
        raise WorkflowError(422, "invalid_decision")
    case = _locked_case(db, case_id)
    _require_no_pending_request(case)
    if reviewer_id in case.intake_editor_ids:
        raise WorkflowError(403, "intake_editor_cannot_sign")
    if document_version != case.document_version:
        raise WorkflowError(409, "stale_document_version")
    if case.status in FINAL_STATUSES:
        raise WorkflowError(409, "case_already_decided")

    analysis = db.scalar(select(Analysis).where(
        Analysis.case_id == case.id, Analysis.document_version == case.document_version,
    ))
    recommendation = analysis.result.get("recommendation") if analysis else None
    matches_recommendation = outcome == "approved" and recommendation in {"approved", "approve"}
    reason = reason.strip() if reason else None
    if not matches_recommendation and not reason:
        raise WorkflowError(422, "decision_reason_required")
    if reason and (len(reason) > 4000 or len(reason) < 8):
        raise WorkflowError(422, "decision_reason_length")

    signatures = list(db.scalars(select(Decision).where(
        Decision.case_id == case.id, Decision.document_version == case.document_version,
    )))
    if any(row.reviewer_id == reviewer_id for row in signatures):
        raise WorkflowError(409, "distinct_second_reviewer_required")
    if signatures and any(row.outcome != outcome for row in signatures):
        raise WorkflowError(409, "second_review_outcome_conflict")
    requires_second = _requires_second_review(case) or bool(signatures)
    confirmed = not requires_second or bool(signatures)
    decision = Decision(
        case_id=case.id, reviewer_id=reviewer_id, reviewer_role=reviewer_role,
        outcome=outcome, reason=reason, document_version=document_version, confirmed=confirmed,
    )
    case.status = outcome if confirmed else "awaiting_second_review"
    db.add(decision)
    db.flush()
    audit(
        db, actor_id=reviewer_id, actor_role=reviewer_role, action="decision", case_id=case.id,
        outcome=case.status,
        details={
            "decision_id": decision.id, "document_version": document_version,
            "reason_recorded": bool(reason), "overrides_recommendation": not matches_recommendation,
            **_decision_evidence(analysis),
        },
    )
    return decision
