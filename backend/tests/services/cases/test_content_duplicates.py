"""Content matching across intake channels, scoped to one provider."""

from datetime import datetime, timedelta
from io import BytesIO

import pytest
from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select

from app.services.analysis.intake import extract_intake_fields
from app.database.models import Case, Document, Submission
from app.workers.processor import process_once


REQUEST = {
    "provider_id": "provider-demo",
    "provider_npi": "1234567890",
    "member_id": "SYN-MEMBER-004",
    "service_code": "SYN-SVC-001",
    "service_date": "2026-12-14",
    "plan_id": "DEMO-HEALTH",
    "diagnosis_codes": ["M54.50", "M54.16"],
}


def submit(client, **overrides):
    response = client.post("/api/intakes/json", json={**REQUEST, **overrides})
    assert response.status_code == 202, response.text
    return response.json()


def queue_ids(client):
    return [case["id"] for case in client.get("/api/cases").json()["cases"]]


def test_changed_reference_and_reordered_codes_match_content(user, sessions):
    client = user("provider")
    first = submit(client, external_id="PORTAL-A")
    second = submit(client, external_id="PORTAL-B", diagnosis_codes=REQUEST["diagnosis_codes"][::-1])
    assert second["id"] == first["id"]
    assert second["received_at"] == first["received_at"]
    assert second["due_at"] == first["due_at"]
    assert queue_ids(client) == [first["id"]]
    with sessions() as db:
        assert db.scalars(select(Submission.case_id)).all() == [first["id"]] * 2


def test_fax_first_real_ocr_and_portal_without_reference(user, sessions):
    clerk = user("intake")
    stream = BytesIO()
    pdf = Canvas(stream)
    pdf.setFont("Helvetica", 16)
    for index, line in enumerate(["Member ID: SYN-MEMBER-004", "Provider NPI: 1234567890",
                                  "Service code: SYN-SVC-001", "Service date: 2026-12-14",
                                  "Diagnosis codes: M54.50", "Plan ID: DEMO-HEALTH"]):
        pdf.drawString(48, 750 - index * 40, line)
    pdf.save()
    data = stream.getvalue()
    fax = clerk.post("/api/intakes/fax", files={"file": ("fax.pdf", data, "application/pdf")}).json()

    def analyze(*, documents, **_):
        return {"recommendation": "manual_review", "extracted": extract_intake_fields(documents[0]["data"])}

    assert process_once(sessions, analyzer=analyze)
    with sessions() as db:
        assert db.get(Case, fax["id"]).plan_id == "DEMO-HEALTH"
    portal = submit(user("provider"), diagnosis_codes=["M54.50"])
    assert portal["id"] == fax["id"]
    retry = clerk.post("/api/intakes/fax", data={"external_id": "RESEND"},
                       files={"file": ("resend.pdf", data, "application/pdf")})
    assert retry.json()["id"] == fax["id"]
    assert queue_ids(clerk) == [fax["id"]]


def test_unit_conflict_requires_review_and_reused_reference_does_not_override_date(user):
    clerk = user("intake")
    first = submit(clerk, external_id="A", requested_units=1)
    other = submit(clerk, external_id="A", requested_units=2)
    assert clerk.get("/api/cases/" + other["id"]).json()["duplicate_candidates"] == [first["id"]]
    later = submit(clerk, external_id="A", service_date="2026-12-16")
    assert later["id"] not in {first["id"], other["id"]}


def test_multiple_matches_and_separate_decision_are_not_auto_merged(user):
    clerk = user("intake")
    first = submit(clerk)
    second = submit(clerk, diagnosis_codes=["M54.16"])
    third = submit(clerk, external_id="NEW")
    path = "/api/cases/" + third["id"]
    assert clerk.get(path).json()["duplicate_candidates"] == [first["id"], second["id"]]
    for item in (first, second):
        result = clerk.post(path + "/duplicate", json={"candidate_id": item["id"], "decision": "separate"})
        assert result.status_code == 200
        assert clerk.post(path + "/duplicate", json={"candidate_id": item["id"], "decision": "merge"}).status_code == 409
    assert len(queue_ids(clerk)) == 3


@pytest.mark.parametrize("changes", [
    {"provider_id": "provider-other"}, {"service_date": "2026-12-15"},
    {"member_id": "SYN-MEMBER-005"}, {"service_code": "SYN-SVC-002"},
])
def test_different_request_cannot_be_merged_even_by_direct_post(user, changes):
    clerk = user("intake")
    first = submit(clerk)
    second = submit(clerk, **changes)
    assert first["id"] != second["id"]
    path = f"/api/cases/{second['id']}"
    assert not clerk.get(path).json().get("duplicate_candidates")
    response = clerk.post(path + "/duplicate", json={"candidate_id": first["id"], "decision": "merge"})
    assert response.status_code in {404, 409, 422}
    assert len(queue_ids(clerk)) == 2


@pytest.mark.parametrize(("codes", "decision"), [([], "merge"), (["M54.16"], "separate")])
def test_only_intake_can_resolve_ambiguous_content(user, codes, decision):
    provider, clerk = user("provider"), user("intake")
    first = submit(provider)
    second = submit(provider, diagnosis_codes=codes)
    assert first["id"] != second["id"]
    path = f"/api/cases/{second['id']}"
    assert clerk.get(path).json()["duplicate_candidates"] == [first["id"]]
    body = {"candidate_id": first["id"], "decision": decision}
    for client in (provider, user("nurse")):
        assert "duplicate_candidates" not in client.get(path).json()
        assert client.post(path + "/duplicate", json=body).status_code == 403
    response = clerk.post(path + "/duplicate", json=body)
    assert response.status_code == 200, response.text
    expected = first if decision == "merge" else second
    assert response.json()["id"] == expected["id"]
    detail = clerk.get(path).json()
    assert detail["id"] == expected["id"]
    assert not detail.get("duplicate_candidates")
    assert submit(provider, diagnosis_codes=codes)["id"] == expected["id"]
    assert len(queue_ids(clerk)) == (1 if decision == "merge" else 2)


def test_async_fax_content_merges_without_reference_and_preserves_receipts(user, sessions):
    clerk = user("intake")
    first = submit(clerk)
    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(stream)
    files = {"file": ("scan.pdf", stream.getvalue(), "application/pdf")}

    def fax():
        result = clerk.post("/api/intakes/fax", files=files, data={"urgency": "expedited"})
        assert result.status_code == 202, result.text
        return result.json()

    def analyze(**_):
        fields = {key: REQUEST[key] for key in ("member_id", "service_code", "service_date", "diagnosis_codes")}
        fields["provider_id"] = REQUEST["provider_npi"]
        return {
            "recommendation": "manual_review",
            "extracted": {key: {"value": value, "confidence": 0.99, "source": "ocr page 1"}
                          for key, value in fields.items()},
        }

    pending = fax()
    # The expedited fax is analyzed before the standard portal request.
    assert process_once(sessions, analyzer=analyze)
    assert queue_ids(clerk) == [first["id"]]
    merged = clerk.get(f"/api/cases/{pending['id']}").json()
    assert merged["id"] == fax()["id"] == first["id"]
    assert merged["received_at"] == first["received_at"]
    assert merged["urgency"] == "expedited"
    assert datetime.fromisoformat(merged["due_at"]) - datetime.fromisoformat(first["received_at"]) == timedelta(hours=72)
    with sessions() as db:
        assert sorted(db.scalars(select(Submission.channel).where(Submission.case_id == first["id"]))) == [
            "fax", "portal",
        ]
        assert db.scalars(select(Document.data).where(Document.case_id == first["id"])).all() == [stream.getvalue()]
