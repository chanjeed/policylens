"""Integration checks for PolicyLens's published API and authorization contract."""

from base64 import b64encode
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy import select

from app.services.auth import revoke_account
from app.database.models import Analysis, Audit, Case, Decision, Document, Job, Submission
from app.presenters.common import redact


def intake(client, *, external_id=None, urgency="standard"):
    response = client.post(
        "/api/intakes/json",
        json={
            "external_id": external_id or str(uuid4()),
            "provider_id": "provider-demo",
            "member_id": "SYN-MEMBER-004",
            "service_code": "SYN-SVC-001",
            "plan_id": "DEMO-HEALTH",
            "urgency": urgency,
        },
    )
    assert response.status_code in {200, 201, 202}, response.text
    return response.json()


@pytest.mark.parametrize("metadata,stage,outcome,source", [
    ({"fixture": "CASE-SYN-001-A"}, None, None, "scripted"),
    ({"model_calls": 0}, None, None, "no_model"),
    ({"model_calls": 1}, "generation", "recorded", "model"),
    ({"model_calls": 1}, "embedding", "recorded", "unknown"),
    ({"model_calls": 1}, "generation", "failed", "unknown"),
    ({}, None, None, "unknown"),
])
def test_recommendation_source(user, sessions, metadata, stage, outcome, source):
    case_id = intake(user("intake"))["id"]
    path = f"/api/cases/{case_id}"
    with sessions.begin() as db:
        job = db.scalar(select(Job).where(Job.case_id == case_id))
        job.status = "completed"
        db.add(Analysis(case_id=case_id, document_version=1,
                        result={"recommendation": "manual_review", **metadata}))
        if stage:
            db.add(Audit(case_id=case_id, actor_id="analysis-worker", actor_role="system",
                         action="model_call", outcome=outcome, details={"job_id": job.id, "stage": stage}))
    nurse = user("nurse")
    assert nurse.get(path).json()["recommendation_source"] == source
    for role in ("provider", "intake"):
        response = user(role).get(path)
        assert response.status_code == 200 and "recommendation_source" not in response.json()
    if source == "model":
        with sessions.begin() as db:
            db.get(Case, case_id).document_version = 2
            db.add(Analysis(case_id=case_id, document_version=2,
                            result={"recommendation": "manual_review", "model_calls": 1}))
        assert nurse.get(path).json()["recommendation_source"] == "unknown"


@pytest.mark.parametrize("role,state", [("provider", "pended_info"), ("intake", "awaiting_second_review")])
def test_withdraw_open_case(user, sessions, role, state):
    case_id = intake(user("intake"))["id"]
    path = f"/api/cases/{case_id}"
    with sessions.begin() as db:
        db.get(Case, case_id).status = state
    client = user(role)
    body = {"reason": "  duplicate request SYN-MEMBER-004 ", "requester_confirmed": role == "intake"}
    assert client.post(path + "/withdraw", json=body).json() == {"status": "withdrawn"}
    assert client.post(path + "/withdraw", json=body).status_code == 409
    detail = user("provider").get(path).json()
    assert detail["status"] == "withdrawn" and "history" not in detail
    with sessions() as db:
        event = db.scalars(select(Audit).where(
            Audit.case_id == case_id, Audit.action == "withdraw", Audit.outcome == "allowed",
        )).one()
        assert event.actor_id == role and event.created_at
        assert event.details["previous_status"] == state
        assert "duplicate request" in event.details["reason"]
        assert "SYN-MEMBER-004" not in event.details["reason"]
        if role == "intake":
            assert event.details["requester_confirmed"]
    assert any(e["event"] == "withdraw" for e in user("nurse").get(path).json()["history"])


def test_withdraw_guardrails(user, sessions):
    case_id = intake(user("intake"))["id"]
    path = f"/api/cases/{case_id}/withdraw"
    body = {"reason": "duplicate"}
    for role, code in [("other-provider", 404), ("physician", 403), ("nurse", 403), ("intake", 422)]:
        assert user(role).post(path, json=body).status_code == code
    provider = user("provider")
    for invalid in [{}, {"reason": "   "}, {"reason": "x" * 2001}]:
        assert provider.post(path, json=invalid).status_code == 422
    with sessions() as db:
        assert db.get(Case, case_id).status != "withdrawn"
    for state in ["approved", "denied", "partially_approved", "partial"]:
        with sessions.begin() as db:
            db.get(Case, case_id).status = state
        assert provider.post(path, json=body).status_code == 409
        with sessions() as db:
            assert db.get(Case, case_id).status == state


def denial_count(sessions, *, actor=None, case_id=None):
    query = select(Audit.id).where(Audit.outcome == "denied")
    if actor is not None:
        query = query.where(Audit.actor_id == actor)
    if case_id is not None:
        query = query.where(Audit.case_id == case_id)
    with sessions() as session:
        return len(session.scalars(query).all())


def sample_pdf():
    content = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(content)
    return content.getvalue()


def test_review_titles_do_not_override_patient_identity():
    case = Case(extracted={})
    assert "Wound Care" not in redact(case, "Wound Care requested.")
    assert "Wound Care" not in redact(case, "Patient name: Wound Care", review_text=True)
    case.extracted = {"patient_name": "Wound Care"}
    assert "Wound Care" not in redact(case, "Wound Care requested.", review_text=True)


def test_service_title_survives_review_with_identifiers_masked(user, sessions):
    case_id = intake(user("intake"))["id"]
    path = f"/api/cases/{case_id}"
    physician = user("physician")
    physician.post(path + "/documents", files={"file": ("note.pdf", sample_pdf(), "application/pdf")})
    detail = physician.get(path).json()
    version = detail["document_version"]
    doc_id = detail["documents"][0]["id"]
    identifiers = ["Alex Example", "SYN-MEMBER-004", "provider-demo", "test@example.invalid",
                   "202-555-0101", "123 Pine Street"]
    text = "Wound Care requested. " + ", ".join(identifiers)
    source = {"page": 1, "document_id": doc_id, "text": text}
    with sessions.begin() as db:
        db.get(Case, case_id).status = "ready"
        db.add(Analysis(case_id=case_id, document_version=version, result={
            "pages": [source], "clinical_summary": [source], "recommendation": "approve",
            "criteria": [{"criterion_id": "C1", "criterion_text": "Wound Care requested.",
                          "result": "met", "citation": source}],
        }))
    nurse = user("nurse")
    detail = nurse.get(path).json()
    criterion = detail["criteria"][0]
    assert detail["clinical_summary"][0]["text"] == criterion["citation"]["text"]
    assert "clinical_summary" not in user("intake").get(path).json()
    assert "clinical_summary" not in user("provider").get(path).json()
    assert criterion["description"] == "Wound Care requested."
    pdf = nurse.get(f"{path}/documents/{doc_id}")
    assert pdf.status_code == 200
    page = PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    response = physician.post(path + "/decisions", json={
        "document_version": version, "outcome": "approved", "reason": text,
    })
    assert response.status_code == 200, response.text
    with sessions() as db:
        saved = db.scalar(select(Decision.reason).where(Decision.case_id == case_id))
    history = nurse.get(path).json()["history"]
    assert next(event["reason"] for event in history if "reason" in event) == saved
    for value in (saved, page, criterion["citation"]["text"]):
        assert "Wound Care requested." in value
        assert "[redacted]" in value
        assert all(identifier not in value for identifier in identifiers)


def test_duplicate_json_intake_keeps_first_receipt_and_expedited_deadline(user):
    client = user("intake")
    external_id = str(uuid4())
    initial = intake(client, external_id=external_id, urgency="expedited")
    duplicate = intake(client, external_id=external_id, urgency="expedited")
    assert initial["id"] == duplicate["id"]
    assert initial["received_at"] == duplicate["received_at"]
    assert initial["due_at"] == duplicate["due_at"]
    receipt = datetime.fromisoformat(initial["received_at"].replace("Z", "+00:00"))
    deadline = datetime.fromisoformat(initial["due_at"].replace("Z", "+00:00"))
    assert (deadline - receipt).total_seconds() == 72 * 60 * 60


def test_unread_fax_urgency_is_not_displayed_as_standard(user, sessions):
    staff = user("intake")
    fax = staff.post("/api/intakes/fax", data={"urgency": "standard"},
                     files={"file": ("synthetic-fax.pdf", sample_pdf(), "application/pdf")}).json()
    path = f"/api/cases/{fax['id']}"
    assert staff.get(path).json()["urgency_review"] == "pending"
    assert fax["case_number"] == "PA-0001042"
    with sessions.begin() as db:
        case = db.get(Case, fax["id"])
        case.status = "needs_review"
        db.add(Analysis(case_id=case.id, document_version=case.document_version, result={"extracted": {}}))
    detail = staff.get(path).json()
    assert detail["urgency_review"] == "not_detected"
    assert detail["fields"]["urgency"] == {"value": None, "confidence": None, "needs_review": True}
    assert staff.get("/api/cases").json()["cases"][0]["urgency_review"] == "not_detected"
    updated = staff.patch(path + "/intake-fields", json={"urgency": "standard"}).json()
    assert "urgency_review" not in updated and updated["urgency"] == "standard"
    assert updated["due_at"] == fax["due_at"]


@pytest.mark.parametrize("confirmed,hours", [("standard", 168), ("expedited", 72)])
def test_intake_verifies_possible_expedited_fax(user, sessions, confirmed, hours):
    staff = user("intake")
    other = intake(staff)
    fax = staff.post("/api/intakes/fax", data={"urgency": "standard"},
                     files={"file": ("synthetic-fax.pdf", sample_pdf(), "application/pdf")}).json()
    path = f"/api/cases/{fax['id']}"
    with sessions.begin() as db:
        case = db.get(Case, fax["id"])
        case.status = "needs_review"
        db.add(Analysis(case_id=case.id, document_version=case.document_version, result={
            "extracted": {"urgency": {"value": "expedited", "confidence": 0.83}},
            "review_flags": ["low_confidence_urgency"],
        }))
    detail = staff.get(path).json()
    assert detail["fields"]["urgency"]["needs_review"]
    assert detail["urgency_review"] == "possible_expedited"
    assert detail["urgency"] == "standard" and detail["due_at"] == fax["due_at"]
    assert "Verify possible expedited" in staff.get("/api/cases").json()["cases"][1]["reason"]
    assert "Verify possible expedited" not in user("provider").get("/api/cases").text
    updated = staff.patch(path + "/intake-fields", json={"urgency": confirmed}).json()
    assert updated["urgency"] == confirmed and updated["received_at"] == fax["received_at"]
    assert not updated["fields"]["urgency"].get("needs_review")
    assert (datetime.fromisoformat(updated["due_at"]) - datetime.fromisoformat(fax["received_at"])).total_seconds() == hours * 3600
    queue = staff.get("/api/cases").json()["cases"]
    assert queue[0]["id"] == (fax["id"] if hours == 72 else other["id"])
    assert all("Verify possible expedited" not in row["reason"] for row in queue)
    with sessions() as db:
        event = db.scalars(select(Audit).where(Audit.case_id == fax["id"], Audit.action == "intake_correction")).one()
        assert event.actor_role == "intake" and event.details["fields"] == ["urgency"]


def test_external_reference_alone_does_not_link_unread_fax(user, sessions):
    client = user("intake")
    external_id = str(uuid4())
    fax = client.post(
        "/api/intakes/fax",
        data={"external_id": external_id, "urgency": "expedited"},
        files={"file": ("synthetic-fax.pdf", sample_pdf(), "application/pdf")},
    )
    assert fax.status_code == 202, fax.text
    first = fax.json()
    second = intake(client, external_id=external_id, urgency="expedited")
    assert first["id"] != second["id"]
    with sessions() as session:
        assert set(session.scalars(select(Submission.channel).where(
            Submission.external_id == external_id,
        ))) == {"fax", "portal"}


def test_information_request_only_includes_unsubmitted_documents(user, sessions):
    staff = user("intake")
    provider = user("provider")
    case_id = intake(staff)["id"]
    path = f"/api/cases/{case_id}"
    with sessions.begin() as db:
        db.get(Case, case_id).missing_fields = [
            "diagnosis_codes", "applicable_policy", "attachments", "unverified clinical label",
        ]
    detail = staff.get(path).json()
    assert detail["intake_review_fields"] == ["diagnosis_codes", "applicable_policy"]
    assert detail["information_request_fields"] == ["attachments"]
    external = provider.get(path).json()
    assert external["missing_fields"] == external["information_request_fields"] == []
    assert external["information_requests"] == []
    assert "intake_review_fields" not in external
    assert "applicable_policy" not in str(external)
    with sessions.begin() as db:
        db.get(Case, case_id).status = "withdrawn"
    closed = staff.get(path).json()
    assert closed["intake_review_fields"] == closed["information_request_fields"] == []
    assert provider.get(path).json()["missing_fields"] == []


def test_unreadable_fax_is_an_internal_check_only(user, sessions):
    staff = user("intake")
    fax = staff.post(
        "/api/intakes/fax", data={"external_id": str(uuid4()), "provider_id": "provider-demo"},
        files={"file": ("synthetic-fax.pdf", sample_pdf(), "application/pdf")},
    )
    case_id = fax.json()["id"]
    path = f"/api/cases/{case_id}"
    gaps = ["member_id", "service_code", "attachments", "applicable_policy"]
    with sessions.begin() as db:
        case = db.get(Case, case_id)
        case.status = "needs_review"
        case.missing_fields = gaps
    detail = staff.get(path).json()
    assert detail["missing_fields"] == detail["intake_review_fields"] == gaps
    assert detail["information_request_fields"] == []
    external = user("provider").get(path).json()
    assert external["information_request_fields"] == external["missing_fields"] == []
    assert "intake_review_fields" not in external


def test_workbench_case_references(user):
    from app.privacy import sanitize_text

    client = user("provider")
    for reference in ("CASE-SYN-001-A", "PA-12345", "FAX-12345"):
        case_id = intake(client, external_id=reference)["id"]
        assert client.get(f"/api/cases/{case_id}").json()["external_id"] == reference
        assert reference in client.get("/api/cases").text
        assert sanitize_text(reference) == "[redacted]"
    for reference in ("SYN-MEMBER-004", "PA-12345-SYN-MEMBER-004", "FAX-1234567890"):
        case_id = intake(client, external_id=reference)["id"]
        assert "[redacted]" in client.get(f"/api/cases/{case_id}").json()["external_id"]


def test_provider_case_visibility_respects_assignment(user, sessions):
    assigned = user("provider")
    other = user("other-provider")
    case_id = intake(assigned)["id"]
    assert assigned.get(f"/api/cases/{case_id}").status_code == 200
    before = denial_count(sessions, actor="other-provider")
    assert other.get(f"/api/cases/{case_id}").status_code in {403, 404}
    assert denial_count(sessions, actor="other-provider") == before + 1
    assert case_id not in other.get("/api/cases").text


def test_intake_does_not_have_raw_clinical_document_access(user, sessions):
    intake_user = user("intake")
    physician = user("physician")
    case = intake(intake_user)
    response = physician.post(
        f"/api/cases/{case['id']}/documents",
        files={"file": ("synthetic-note.pdf", sample_pdf(), "application/pdf")},
    )
    assert response.status_code in {200, 201, 202}, response.text
    detail = physician.get(f"/api/cases/{case['id']}").json()
    document_id = detail["documents"][0]["id"]
    document_url = f"/api/cases/{case['id']}/documents/{document_id}/original"
    assert physician.get(document_url).status_code == 200
    before = denial_count(sessions, actor="nurse", case_id=case["id"])
    assert user("nurse").get(document_url).status_code == 403
    assert denial_count(sessions, actor="nurse", case_id=case["id"]) == before + 1
    before = denial_count(sessions, actor="intake", case_id=case["id"])
    assert intake_user.get(document_url).status_code in {403, 404}
    assert denial_count(sessions, actor="intake", case_id=case["id"]) == before + 1


def test_nurse_cannot_register_denial(user, sessions):
    case = intake(user("intake"))
    nurse = user("nurse")
    before = denial_count(sessions, actor="nurse", case_id=case["id"])
    response = nurse.post(
        f"/api/cases/{case['id']}/decisions",
        json={
            "outcome": "denied",
            "reason": "Synthetic criterion is not documented",
            "document_version": case["document_version"],
        },
    )
    assert response.status_code == 403
    assert denial_count(sessions, actor="nurse", case_id=case["id"]) == before + 1
    assert nurse.get(f"/api/cases/{case['id']}").json()["status"] != "denied"


def test_revocation_invalidates_an_already_open_session(user, sessions):
    case_id = intake(user("intake"))["id"]
    nurse = user("nurse")
    opened = nurse.get(f"/api/cases/{case_id}")
    assert opened.status_code == 200
    assert opened.headers["cache-control"] == "private, no-store"
    with sessions.begin() as session:
        revoke_account(session, "nurse")
    before = denial_count(sessions)
    denied = nurse.get(f"/api/cases/{case_id}")
    assert denied.status_code == 401
    assert denial_count(sessions) == before + 1


def test_unmasking_is_limited_to_entitled_role(user, sessions):
    case_id = intake(user("intake"))["id"]
    url = f"/api/cases/{case_id}/identifiers"
    for role in ("physician", "second-physician", "nurse"):
        result = user(role).get(url)
        assert result.status_code == 200
        assert result.json() == {"member_id": "SYN-MEMBER-004", "provider_id": "provider-demo"}
    for role in ("intake", "provider"):
        before = denial_count(sessions, actor=role, case_id=case_id)
        result = user(role).get(url)
        assert result.status_code == 403
        assert "SYN-MEMBER-004" not in result.text
        assert denial_count(sessions, actor=role, case_id=case_id) == before + 1


FHIR_PATH = "/api/fhir/Claim/$submit"


def fhir_bundle():
    return json.loads((Path(__file__).resolve().parents[1] / "fhir-request.json").read_text())


def test_fhir_receipt_replay_and_portal_match(user, sessions):
    client = user("provider")
    bundle = fhir_bundle()
    response = client.post(FHIR_PATH, content=json.dumps(bundle), headers={"Content-Type": "application/fhir+json"})
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/fhir+json"
    assert "SYN-MEMBER" not in response.text
    receipt = response.json()["entry"][0]["resource"]
    assert receipt["resourceType"] == "ClaimResponse" and receipt["outcome"] == "queued"
    assert receipt["identifier"] == [{"value": "PA-0001042"}]
    case_id = receipt["id"]
    assert response.headers["location"] == f"/api/cases/{case_id}"
    assert client.post(FHIR_PATH, json=bundle).json() == response.json()
    assert user("other-provider").get(response.headers["location"]).status_code == 404
    assert any(item["id"] == case_id for item in user("nurse").get("/api/cases").json()["cases"])
    with sessions() as db:
        case = db.get(Case, case_id)
        assert (case.deadline_at - case.received_at).total_seconds() == 72 * 3600
        assert case.extracted["urgency"]["source"] == "fhir"
        assert case.extracted["diagnosis_codes"]["value"] == ["M54.50"]
        assert case.extracted["service_date"]["value"] == "2027-01-06"
        assert db.scalars(select(Job).where(Job.case_id == case_id)).one()
        assert db.scalars(select(Submission).where(Submission.case_id == case_id)).one().channel == "fhir"
    portal = client.post("/api/intakes/json", json={
        "member_id": "SYN-MEMBER-004", "service_code": "SYN-SVC-001", "plan_id": "DEMO-HEALTH",
        "service_date": "2027-01-06", "diagnosis_codes": ["M54.50"], "urgency": "expedited",
    }).json()
    assert portal["id"] == case_id and portal["document_version"] == 1
    assert portal["case_number"] == receipt["identifier"][0]["value"]
    bundle["entry"][0]["resource"]["item"][0]["productOrService"]["coding"][0]["code"] = "OTHER"
    assert client.post(FHIR_PATH, json=bundle).status_code == 409


def test_fhir_boundaries(user, sessions):
    client = user("intake")
    bundle = fhir_bundle()
    assert user("nurse").post(FHIR_PATH, json=bundle).status_code == 403
    assert user("other-provider").post(FHIR_PATH, json=bundle).status_code == 403
    assert client.post("/api/intakes/json", json=bundle).status_code == 422
    assert client.post(FHIR_PATH, json={"member_id": "portal"}).status_code == 422
    for mutate in (
        lambda b, c: c.update(use="claim"),
        lambda b, c: c.update(priority={"coding": [{"system": "unknown", "code": "urgent"}]}),
        lambda b, c: c["item"].append({**c["item"][0], "sequence": 2}),
        lambda b, c: c.update(patient={"reference": "https://example.org/outside"}),
        lambda b, c: b["entry"].append(b["entry"][1]),
        lambda b, c: b["entry"][4]["resource"].update(beneficiary=c["provider"]),
        lambda b, c: c.update(insurance=[None]),
        lambda b, c: c["item"][0].update(diagnosisSequence=[8]),
        lambda b, c: c["item"][0].update(informationSequence=[1]),
        lambda b, c: b["entry"].append({"resource": {"resourceType": "DocumentReference", "id": "unlinked"}}),
        lambda b, c: c.update(supportingInfo=[{"sequence": 1, "valueAttachment": {
            "contentType": "application/pdf", "url": "file:///example.pdf"}}]),
    ):
        invalid = fhir_bundle()
        mutate(invalid, invalid["entry"][0]["resource"])
        failure = client.post(FHIR_PATH, json=invalid)
        assert failure.status_code == 422 and "SYN-MEMBER" not in failure.text
    with sessions() as db:
        assert db.scalar(select(Case)) is None
        assert db.scalar(select(Job)) is None
        assert "SYN-MEMBER" not in str(db.scalars(select(Audit.details)).all())


def test_fhir_linked_pdf_and_standard_deadline(user, sessions):
    bundle = fhir_bundle()
    claim = bundle["entry"][0]["resource"]
    claim["priority"]["coding"][0]["code"] = "normal"
    link = f"urn:uuid:{uuid4()}"
    claim["supportingInfo"] = [{"sequence": 1, "valueReference": {"reference": link}}]
    data = sample_pdf()
    bundle["entry"].append({"fullUrl": link, "resource": {
        "resourceType": "DocumentReference", "status": "current", "subject": claim["patient"],
        "content": [{"attachment": {"contentType": "application/pdf", "data": b64encode(data).decode()}}],
    }})
    result = user("intake").post(FHIR_PATH, json=bundle)
    assert result.status_code == 200, result.text
    with sessions() as db:
        case = db.scalars(select(Case)).one()
        assert (case.deadline_at - case.received_at).total_seconds() == 168 * 3600
        doc = db.scalars(select(Document)).one()
        assert doc.kind == "fhir" and doc.data == data


def test_document_requirements_are_scoped_and_create_no_case(user, sessions, monkeypatch):
    from dataclasses import replace
    from datetime import date

    from app.services.documents import requirements as document_requirements
    from app.services.policies.search import load_policies

    path = "/api/document-requirements"
    query = {"plan_id": " demo-health ", "service_code": "syn-svc-001"}
    policy = replace(load_policies()[0], effective_date=date(2020, 1, 1))
    note = replace(policy.criteria[0], required_documents=(" CLINICIAN  request note ",))
    current = replace(policy, criteria=(*policy.criteria, note))
    editions = [current, replace(policy, version="2", effective_date=date.max, criteria=())]
    monkeypatch.setattr(document_requirements, "catalog", lambda db: tuple(editions))
    provider = user("provider")
    result = provider.post(path, json=query)
    assert result.status_code == 200
    assert result.json() == {
        "status": "matched", "policy_id": "SYN-001", "version": "1", "title": policy.title,
        "documents": ["clinician request note", "conservative care summary"],
    }
    assert provider.post(path, json={**query, "member_id": "private"}).status_code == 422
    assert provider.post(path, json={**query, "plan_id": " "}).status_code == 422
    assert user("nurse").post(path, json=query).status_code == 403
    assert user("intake").post(path, json=query).json() == result.json()
    with sessions() as db:
        assert db.scalar(select(Case)) is None
        assert db.scalar(select(Job)) is None
        assert db.scalar(select(Submission)) is None
        logs = db.scalars(select(Audit).where(Audit.action == "document_requirements")).all()
        assert [row.outcome for row in logs].count("allowed") == 2
        assert any(row.outcome == "denied" for row in logs)
        assert all("demo-health" not in str(row.details) for row in logs)

    editions.append(replace(current, id="ANOTHER"))
    ambiguous = provider.post(path, json=query).json()
    assert ambiguous["status"] == "ambiguous" and not ambiguous["documents"]
    blank = replace(note, required_documents=())
    editions[:] = [replace(current, criteria=(blank, current.criteria[0]))]
    partial = provider.post(path, json=query).json()
    assert partial["status"] == "incomplete" and partial["documents"] == ["clinician request note"]
    editions[:] = [replace(current, criteria=(blank,))]
    assert provider.post(path, json=query).json()["status"] == "incomplete"
    editions.clear()
    assert provider.post(path, json=query).json()["status"] == "unmatched"
