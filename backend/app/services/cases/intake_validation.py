"""Validate submissions and derive their retry keys before database changes."""

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any, Literal

from app.core.constants import URGENCY_HOURS
from app.core.errors import WorkflowError
from app.services.documents.validation import MAX_PORTAL_DOCUMENTS, document_identity, portal_document, safe_filename
from .documents import validate_document


@dataclass(frozen=True, repr=False)
class IntakeRequest:
    """A normalized request. The key identifies a retry and the digest verifies its contents."""

    provider_id: str
    actor_id: str
    actor_role: str
    channel: Literal["portal", "fhir", "fax"]
    external_id: str | None
    request_key: str
    digest: str
    details: dict
    documents: list[tuple[str, bytes]]


def prepare_json_request(
    *, provider_id: str, actor_id: str, actor_role: str, channel: Literal["portal", "fhir"], payload: dict,
) -> IntakeRequest:
    external_id = validated_text(payload.get("external_id", payload.get("case_id")), 128)
    submission_id = validated_text(payload.get("submission_id"), 128)
    details = intake_details(payload)
    for key in ("requested_units", "encounter_id"):
        if payload.get(key) is not None:
            details[key] = payload[key]
    documents = portal_documents(payload)
    message = {"external_id": external_id, **details, "files": [document_identity(data) for _, data in documents]}
    digest = sha256(json.dumps(message, sort_keys=True).encode()).hexdigest()
    return IntakeRequest(
        provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, channel=channel,
        external_id=external_id, request_key=submission_id or digest, digest=digest,
        details=details, documents=documents,
    )


def prepare_fax_request(
    *, provider_id: str, actor_id: str, actor_role: str, filename: str, data: bytes,
    external_id: str | None, urgency: str,
) -> IntakeRequest:
    external_id = validated_text(external_id, 128)
    digest = validate_document(data)
    details = intake_details({"urgency": urgency})
    request_digest = sha256(f"{digest}||{urgency}".encode()).hexdigest()
    return IntakeRequest(
        provider_id=provider_id, actor_id=actor_id, actor_role=actor_role, channel="fax",
        external_id=external_id, request_key=digest, digest=request_digest,
        details=details, documents=[(safe_filename(filename), data)],
    )


def validated_text(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit or any(ord(char) < 32 for char in value):
        raise WorkflowError(422, "invalid_intake_value")
    return value.strip() or None


def intake_details(payload: dict) -> dict:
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
        "member_id": validated_text(payload.get("member_id"), 128),
        "provider_npi": validated_text(payload.get("provider_npi"), 24),
        "service_code": validated_text(payload.get("service_code"), 64),
        "plan_id": validated_text(payload.get("plan_id"), 96),
        "policy_id": validated_text(payload.get("policy_id"), 96),
        "estimated_cost": estimated_cost,
        "urgency": urgency,
        "service_date": validated_text(payload.get("service_date"), 32),
        "diagnosis_codes": [code for value in diagnoses if (code := validated_text(value, 24))],
    }


def portal_documents(payload: dict) -> list[tuple[str, bytes]]:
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
