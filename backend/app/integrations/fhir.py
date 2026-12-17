"""Self-contained FHIR R4 prior authorization intake for the synthetic demo."""

from datetime import date, datetime
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field

from app.core.errors import WorkflowError
from app.core.time import utc


BASE = "https://example.org/policylens"
NPI = "http://hl7.org/fhir/sid/us-npi"
PRIORITIES = {"normal": "standard", "stat": "expedited"}
INVALID = "invalid_fhir_bundle"


def require(condition, code=INVALID):
    if not condition:
        raise WorkflowError(422, code)


def obj(value) -> dict:
    require(isinstance(value, dict))
    return value


def text(value) -> str:
    require(isinstance(value, str) and bool(value.strip()) and value == value.strip()
            and value.isprintable() and len(value) <= 512)
    return value


def rows(resource: dict, field: str) -> list[dict]:
    values = resource.get(field, [])
    require(isinstance(values, list) and all(isinstance(v, dict) for v in values))
    return values


def one(values: list, error=INVALID) -> dict:
    require(len(values) == 1, error)
    return values[0]


def coding(concept) -> dict:
    value = one(rows(obj(concept), "coding"))
    return {"system": text(value.get("system")), "code": text(value.get("code"))}


def identifier(resource: dict) -> str:
    return text(one(rows(resource, "identifier")).get("value"))


def sequences(resource: dict, key: str) -> list[dict]:
    entries = rows(resource, key)
    seen = set()
    for entry in entries:
        seq = entry.get("sequence")
        require(type(seq) is int and seq > 0 and seq not in seen)
        seen.add(seq)
    return entries


def check_links(item: dict, field: str, entries: list[dict]) -> None:
    if field in item:
        links = item[field]
        require(isinstance(links, list) and all(type(link) is int for link in links)
                and sorted(links) == sorted(row["sequence"] for row in entries), "invalid_fhir_reference")


class Entry(BaseModel):
    fullUrl: str | None = None
    resource: dict


class RequestBundle(BaseModel):
    resourceType: Literal["Bundle"]
    type: Literal["collection"]
    identifier: dict
    entry: list[Entry] = Field(min_length=1, max_length=100)


class Resources:
    """Resolve exact fullUrl and unambiguous ResourceType/id links in this Bundle only."""

    def __init__(self, bundle: RequestBundle):
        self.index = {}
        self.document_count = 0
        claims = []
        for entry in bundle.entry:
            resource = entry.resource
            kind = text(resource.get("resourceType"))
            if kind == "Claim":
                claims.append(resource)
            if kind == "DocumentReference":
                self.document_count += 1
            keys = set()
            if entry.fullUrl is not None:
                keys.add(text(entry.fullUrl))
            if "id" in resource:
                keys.add(f"{kind}/{text(resource['id'])}")
            require(keys and keys.isdisjoint(self.index), "invalid_fhir_reference")
            for key in keys:
                self.index[key] = resource
        self.claim = one(claims, "invalid_fhir_claim")

    def resolve(self, link, kind: str) -> dict:
        resource = self.index.get(text(obj(link).get("reference")))
        require(resource is not None and resource["resourceType"] == kind, "invalid_fhir_reference")
        return resource

    def documents(self, patient: dict, item: dict) -> list[dict]:
        documents = []
        supporting = sequences(self.claim, "supportingInfo")
        check_links(item, "informationSequence", supporting)
        linked = set()
        for info in supporting:
            require(("valueAttachment" in info) != ("valueReference" in info), "invalid_fhir_reference")
            if "valueAttachment" in info:
                attachment = obj(info["valueAttachment"])
            else:
                doc = self.resolve(info.get("valueReference"), "DocumentReference")
                linked.add(id(doc))
                require(doc.get("status") == "current" and self.resolve(doc.get("subject"), "Patient") is patient,
                        "invalid_fhir_reference")
                attachment = obj(one(rows(doc, "content")).get("attachment"))
            require(attachment.get("contentType") == "application/pdf" and isinstance(attachment.get("data"), str),
                    "fhir_inline_pdf_required")
            documents.append({"filename": f"support-{info['sequence']}.pdf", "content_base64": attachment["data"]})
        require(len(linked) == self.document_count, "invalid_fhir_reference")
        return documents

    def payload(self, submission: dict) -> dict:
        claim = self.claim
        require(claim.get("status") == "active" and claim.get("use") == "preauthorization", "invalid_fhir_claim")
        claim_type = coding(claim.get("type"))
        require(claim_type["system"] == "http://terminology.hl7.org/CodeSystem/claim-type"
                and claim_type["code"] in {"professional", "institutional", "oral", "pharmacy", "vision"})
        priority = coding(claim.get("priority"))
        require(priority["system"] == "http://terminology.hl7.org/CodeSystem/processpriority"
                and priority["code"] in PRIORITIES, "invalid_fhir_priority")
        item = one(sequences(claim, "item"), "fhir_single_service_required")
        units = obj(item["quantity"]).get("value") if "quantity" in item else None
        if units is not None:
            require(type(units) is int and 0 < units < 2**31, INVALID)
        try:
            datetime.fromisoformat(text(claim.get("created")))
            if "servicedDate" in item:
                date.fromisoformat(text(item["servicedDate"]))
        except ValueError as error:
            raise WorkflowError(422, INVALID) from error
        require("servicedPeriod" not in item and "detail" not in item, "fhir_single_service_required")

        patient = self.resolve(claim.get("patient"), "Patient")
        provider = self.resolve(claim.get("provider"), "Organization")
        insurer = self.resolve(claim.get("insurer"), "Organization")
        insurance = one(sequences(claim, "insurance"))
        coverage = self.resolve(insurance.get("coverage"), "Coverage")
        require(insurance.get("focal") is True and coverage.get("status") == "active"
                and provider is not insurer and self.resolve(coverage.get("beneficiary"), "Patient") is patient
                and self.resolve(one(rows(coverage, "payor")), "Organization") is insurer, "invalid_fhir_reference")
        plans = [v for v in rows(coverage, "class") if coding(v.get("type"))["code"] == "plan"]
        plan_id = text(one(plans).get("value")) if plans else None
        provider_id = identifier(provider)
        provider_system = provider["identifier"][0].get("system")
        require(provider_system in (NPI, f"{BASE}/synthetic-provider-npi", f"{BASE}/provider"))
        is_npi = provider_system != f"{BASE}/provider"
        if is_npi:
            require(len(provider_id) == 10 and provider_id.isascii() and provider_id.isdigit())
        require(len(provider_id) <= 128)

        for link in rows(item, "encounter"):
            encounter = self.resolve(link, "Encounter")
            require(self.resolve(encounter.get("subject"), "Patient") is patient, "invalid_fhir_reference")
        diagnoses = []
        diagnosis_entries = sequences(claim, "diagnosis")
        check_links(item, "diagnosisSequence", diagnosis_entries)
        for diagnosis in diagnosis_entries:
            require(("diagnosisReference" in diagnosis) != ("diagnosisCodeableConcept" in diagnosis))
            if "diagnosisReference" in diagnosis:
                condition = self.resolve(diagnosis["diagnosisReference"], "Condition")
                require(self.resolve(condition.get("subject"), "Patient") is patient, "invalid_fhir_reference")
                concept = condition.get("code")
            else:
                concept = diagnosis.get("diagnosisCodeableConcept")
            diagnoses.append(coding(concept)["code"])
        policies = [ext for ext in rows(claim, "extension")
                    if ext.get("url") == f"{BASE}/StructureDefinition/medical-policy"]
        submission_key = text(submission.get("system")) + "\n" + text(submission.get("value"))
        return {
            "external_id": identifier(claim),
            "submission_id": sha256(submission_key.encode()).hexdigest(),
            "provider_id": provider_id,
            "provider_npi": provider_id if is_npi else None,
            "member_id": identifier(patient),
            "plan_id": plan_id,
            "policy_id": text(obj(one(policies).get("valueIdentifier")).get("value")) if policies else None,
            "service_code": coding(item.get("productOrService"))["code"],
            "service_date": item.get("servicedDate"),
            "requested_units": units,
            "diagnosis_codes": diagnoses,
            "urgency": PRIORITIES[priority["code"]],
            "documents": self.documents(patient, item),
        }


def receipt(case, claim: dict) -> dict:
    """Acknowledge the submission without echoing patient identifiers or implying approval."""
    response = {
        "resourceType": "ClaimResponse", "id": case.id, "status": "active",
        "identifier": [{"value": case.case_number}],
        "type": {"coding": [coding(claim["type"])]}, "use": "preauthorization",
        "patient": {"display": "Masked patient"}, "insurer": {"display": "PolicyLens demo payer"},
        "created": utc(case.received_at).isoformat(), "outcome": "queued",
        "disposition": "Receipt only. Check the case for its current review status.",
    }
    return {"resourceType": "Bundle", "type": "collection",
            "entry": [{"fullUrl": f"urn:uuid:{case.id}", "resource": response}]}
