"""Document requirements and portal, FHIR, and fax submissions."""

from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.services.documents import requirements as document_requirements
from app.integrations import fhir
from app.core.errors import WorkflowError
from app.services.cases.intake import intake_fax, intake_json
from app.dependencies.access import Authenticated, Database, deny, record
from app.services.auth import Principal
from ..presenters import case_summary
from app.schemas import PortalRequest, Reference
from .shared import require_capability, upload_bytes


router = APIRouter(prefix="/api")


def _submitter(db: Session, principal: Principal, requested: str | None) -> str:
    require_capability(db, principal, "intake", "submit")
    if principal.provider_id and requested and requested != principal.provider_id:
        deny(db, principal, "submit", "provider_scope_required")
    return principal.provider_id or requested or "provider-demo"


@router.post("/document-requirements")
def required_documents(
    body: document_requirements.ServiceLookup, db: Database, principal: Authenticated,
) -> document_requirements.Checklist:
    """Preview the document list without opening a case or sending data to a model."""
    require_capability(db, principal, "intake", "document_requirements")
    result = document_requirements.preview(db, body)
    record(db, principal, "document_requirements", "allowed", details={"status": result.status})
    return result


@router.post("/intakes/json", status_code=202)
def submit_json(body: PortalRequest, db: Database, principal: Authenticated) -> dict:
    provider_id = _submitter(db, principal, body.provider_id or principal.provider_id or body.provider_npi)
    try:
        item = intake_json(db, provider_id=provider_id, actor_id=principal.account,
                           actor_role=principal.role, payload=body.payload())
    except WorkflowError as error:
        deny(db, principal, "submit", error.code, status=error.status_code)
    db.commit()
    return case_summary(item)


@router.post("/fhir/Claim/$submit", responses={200: {"content": {"application/fhir+json": {}}}})
def submit_fhir(body: fhir.RequestBundle, db: Database, principal: Authenticated) -> JSONResponse:
    """Accept a single-service R4 preauthorization and acknowledge receipt only."""
    require_capability(db, principal, "intake", "submit")
    try:
        resources = fhir.Resources(body)
        payload = resources.payload(body.identifier)
        sender = _submitter(db, principal, payload["provider_id"])
        item = intake_json(
            db, provider_id=sender, actor_id=principal.account, actor_role=principal.role,
            payload=payload, channel="fhir",
        )
        receipt = fhir.receipt(item, resources.claim)
    except WorkflowError as error:
        deny(db, principal, "submit", error.code, status=error.status_code)
    db.commit()
    return JSONResponse(receipt, media_type="application/fhir+json", headers={"Location": f"/api/cases/{item.id}"})


@router.post("/intakes/fax", status_code=202)
def submit_fax(
    db: Database, principal: Authenticated, file: Annotated[UploadFile, File()],
    external_id: Annotated[Reference | None, Form()] = None,
    provider_id: Annotated[Reference | None, Form()] = None,
    urgency: Annotated[Literal["standard", "expedited"], Form()] = "standard",
) -> dict:
    sender = _submitter(db, principal, provider_id)
    try:
        item = intake_fax(
            db, provider_id=sender, actor_id=principal.account, actor_role=principal.role,
            filename=file.filename or "fax.pdf", data=upload_bytes(file), external_id=external_id, urgency=urgency,
        )
    except WorkflowError as error:
        deny(db, principal, "submit", error.code, status=error.status_code)
    db.commit()
    return case_summary(item)
