"""FHIR R4 encoding and local consistency checks for synthetic PA submissions."""

from collections import Counter
from uuid import NAMESPACE_URL, uuid5


BASE = "https://example.org/policylens"
TERMINOLOGY = "http://terminology.hl7.org/CodeSystem"
ACT_CODE = f"{TERMINOLOGY}/v3-ActCode"
CLAIM_TYPE = f"{TERMINOLOGY}/claim-type"
COVERAGE_CLASS = f"{TERMINOLOGY}/coverage-class"
ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"
NPI = f"{BASE}/synthetic-provider-npi"
POLICY_EXTENSION = f"{BASE}/StructureDefinition/medical-policy"
PRIORITY = f"{TERMINOLOGY}/processpriority"
SERVICE = f"{BASE}/CodeSystem/synthetic-service"
SUPPORTING_INFO = f"{TERMINOLOGY}/claiminformationcategory"
ENCOUNTER_CLASSES = {
    "ambulatory": "AMB",
    "emergency": "EMER",
    "home": "HH",
    "inpatient": "IMP",
    "outpatient": "AMB",
    "urgentcare": "AMB",
    "virtual": "VR",
    "wellness": "AMB",
}


def identifier(system, value):
    return {"system": system, "value": value}


def concept(system, code):
    return {"coding": [{"system": system, "code": code}]}


def make_bundle(case: dict, submission_id: str, received_at: str) -> dict:
    """Return one self-contained R4 collection for an intake submission."""
    entries = []

    def add(resource_type, key, **elements):
        resource_id = str(uuid5(NAMESPACE_URL, f"{BASE}/{resource_type}/{key}"))
        full_url = f"urn:uuid:{resource_id}"
        entries.append({
            "fullUrl": full_url,
            "resource": {"resourceType": resource_type, "id": resource_id, **elements},
        })
        return {"reference": full_url}

    patient = add(
        "Patient", case["member_id"],
        identifier=[identifier(f"{BASE}/member", case["member_id"])],
    )
    provider = add(
        "Organization", f"provider/{case['provider_npi']}",
        identifier=[identifier(NPI, case["provider_npi"])],
    )
    insurer = add(
        "Organization", f"insurer/{case['plan_id']}",
        name="Synthetic PolicyLens insurer",
    )
    coverage = add(
        "Coverage", f"{case['member_id']}/{case['plan_id']}", status="active",
        beneficiary=patient, payor=[insurer],
        **{"class": [{"type": concept(COVERAGE_CLASS, "plan"), "value": case["plan_id"]}]},
    )
    source_class = ENCOUNTER_CLASSES.get(case.get("encounter_class", "").strip().lower())
    encounter_class = (
        {"system": ACT_CODE, "code": source_class}
        if source_class
        else {"system": f"{TERMINOLOGY}/v3-NullFlavor", "code": "UNK"}
    )
    encounter = add(
        "Encounter", case["encounter_id"], status="finished", subject=patient,
        identifier=[identifier(f"{BASE}/encounter", case["encounter_id"])],
        serviceProvider=provider, **{"class": encounter_class},
    )

    supporting_info = []
    for number, path in enumerate(case["attachments"], 1):
        document = add(
            "DocumentReference", f"{case['member_id']}/{path}", status="current",
            subject=patient,
            content=[{"attachment": {"contentType": "application/pdf", "url": path}}],
        )
        supporting_info.append({
            "sequence": number,
            "category": concept(SUPPORTING_INFO, "attachment"),
            "valueReference": document,
        })

    diagnosis = [
        {"sequence": index, "diagnosisCodeableConcept": concept(ICD10, code)}
        for index, code in enumerate(case["diagnosis_codes"], 1)
    ]
    item = {
        "sequence": 1,
        "productOrService": concept(SERVICE, case["service_code"]),
        "servicedDate": case["service_date"],
        "encounter": [encounter],
    }
    claim_details = {}
    if diagnosis:
        item["diagnosisSequence"] = [entry["sequence"] for entry in diagnosis]
        claim_details["diagnosis"] = diagnosis
    if supporting_info:
        item["informationSequence"] = [entry["sequence"] for entry in supporting_info]
        claim_details["supportingInfo"] = supporting_info
    add(
        "Claim", case["case_id"],
        identifier=[identifier(f"{BASE}/case", case["case_id"])],
        extension=[{
            "url": POLICY_EXTENSION,
            "valueIdentifier": identifier(f"{BASE}/policy", case["policy_id"]),
        }],
        status="active", type=concept(CLAIM_TYPE, "professional"), use="preauthorization",
        patient=patient, created=case["first_received_at"], insurer=insurer, provider=provider,
        priority=concept(PRIORITY, "stat" if case["urgency"] == "expedited" else "normal"),
        insurance=[{"sequence": 1, "focal": True, "coverage": coverage}],
        item=[item], **claim_details,
    )
    return {
        "resourceType": "Bundle", "type": "collection", "timestamp": received_at,
        "identifier": identifier(f"{BASE}/submission", submission_id), "entry": entries,
    }


def verify_bundle(bundle: dict, case: dict, submission_id: str, received_at: str) -> None:
    """Check the intake fields and reference graph against the expected source row."""
    def require(condition, description):
        if not condition:
            raise ValueError(f"{submission_id}: invalid FHIR {description}")

    def resolve(reference, resource_type):
        resource = resources.get(reference["reference"], {})
        require(resource.get("resourceType") == resource_type, f"{resource_type} reference")
        return resource

    require(bundle["resourceType"] == "Bundle" and bundle["type"] == "collection", "Bundle type")
    require(bundle["timestamp"] == received_at, "Bundle timestamp")
    require(bundle["identifier"] == identifier(f"{BASE}/submission", submission_id), "submission ID")
    resources = {}
    for entry in bundle["entry"]:
        full_url = entry["fullUrl"]
        resource = entry["resource"]
        require(full_url == f"urn:uuid:{resource['id']}" and full_url not in resources, "entry URL")
        resources[full_url] = resource
    expected_types = Counter(Patient=1, Organization=2, Encounter=1, Coverage=1, Claim=1)
    if case["attachments"]:
        expected_types["DocumentReference"] = len(case["attachments"])
    require(Counter(r["resourceType"] for r in resources.values()) == expected_types, "resource types")

    claim = next(resource for resource in resources.values() if resource["resourceType"] == "Claim")
    require(claim["use"] == "preauthorization" and claim["status"] == "active", "Claim use and status")
    require(claim["type"] == concept(CLAIM_TYPE, "professional"), "Claim type")
    require(claim["created"] == case["first_received_at"], "Claim date")
    require(claim["identifier"] == [identifier(f"{BASE}/case", case["case_id"])], "case ID")
    require(claim["extension"] == [{
        "url": POLICY_EXTENSION,
        "valueIdentifier": identifier(f"{BASE}/policy", case["policy_id"]),
    }], "policy ID")
    require(claim["priority"] == concept(
        PRIORITY, "stat" if case["urgency"] == "expedited" else "normal",
    ), "priority")

    patient = resolve(claim["patient"], "Patient")
    require(patient["identifier"] == [identifier(f"{BASE}/member", case["member_id"])], "member ID")
    provider = resolve(claim["provider"], "Organization")
    require(provider["identifier"] == [identifier(NPI, case["provider_npi"])], "provider NPI")
    resolve(claim["insurer"], "Organization")
    require(claim["insurer"] != claim["provider"], "distinct insurer and provider")
    require(len(claim["insurance"]) == 1, "insurance count")
    insurance = claim["insurance"][0]
    require(insurance["sequence"] == 1 and insurance["focal"] is True, "focal insurance")
    coverage = resolve(insurance["coverage"], "Coverage")
    require(coverage["status"] == "active", "coverage status")
    require(coverage["beneficiary"] == claim["patient"], "coverage beneficiary")
    require(coverage["payor"] == [claim["insurer"]], "coverage payor")
    require(coverage["class"] == [
        {"type": concept(COVERAGE_CLASS, "plan"), "value": case["plan_id"]},
    ], "coverage plan")

    require(len(claim["item"]) == 1, "service count")
    item = claim["item"][0]
    require(item["sequence"] == 1, "service sequence")
    require(item["productOrService"] == concept(SERVICE, case["service_code"]), "service code")
    require(item["servicedDate"] == case["service_date"], "service date")
    require(len(item["encounter"]) == 1, "encounter count")
    encounter = resolve(item["encounter"][0], "Encounter")
    require(encounter["identifier"] == [identifier(
        f"{BASE}/encounter", case["encounter_id"],
    )], "encounter ID")
    require(encounter["subject"] == claim["patient"], "encounter patient")
    require(encounter["serviceProvider"] == claim["provider"], "encounter provider")

    diagnosis = claim.get("diagnosis", [])
    diagnosis_numbers = list(range(1, len(case["diagnosis_codes"]) + 1))
    require([entry["sequence"] for entry in diagnosis] == diagnosis_numbers, "diagnosis sequence")
    require(item.get("diagnosisSequence", []) == diagnosis_numbers, "service diagnosis links")
    require(
        [entry["diagnosisCodeableConcept"] for entry in diagnosis]
        == [concept(ICD10, code) for code in case["diagnosis_codes"]],
        "diagnosis codes",
    )

    supporting_info = claim.get("supportingInfo", [])
    attachment_numbers = list(range(1, len(case["attachments"]) + 1))
    require([entry["sequence"] for entry in supporting_info] == attachment_numbers, "attachment sequence")
    require(item.get("informationSequence", []) == attachment_numbers, "service attachment links")
    for entry, path in zip(supporting_info, case["attachments"]):
        require(entry["category"] == concept(SUPPORTING_INFO, "attachment"), "attachment category")
        document = resolve(entry["valueReference"], "DocumentReference")
        require(document["status"] == "current", "document status")
        require(document["subject"] == claim["patient"], "document patient")
        require(document["content"] == [
            {"attachment": {"contentType": "application/pdf", "url": path}},
        ], "document content")
