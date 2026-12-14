"""Role, version and transactional boundaries for requests and replies."""

from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

from pypdf import PdfWriter
import pytest
from sqlalchemy import select

from app.workers import processor as worker
from app.database.models import Audit, Case, Document, Job


def new_case(client):
    response = client.post("/api/intakes/json", json={
        "external_id": str(uuid4()), "provider_id": "provider-demo", "service_code": "SYN-SVC-001",
        "member_id": "SYN-MEMBER-007", "diagnosis_codes": ["M54.50"],
    })
    assert response.status_code == 202
    return response.json()


def draft(case, requires_pdf=True):
    return dict(action="save", message="Please confirm the service and include supporting records.",
                document_version=case["document_version"], revision=0, requires_pdf=requires_pdf,
                due_at=(datetime.now(UTC) + timedelta(hours=24)).isoformat())


def attachment():
    content = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.write(content)
    return {"file": ("records.pdf", content.getvalue(), "application/pdf")}


def issue(staff, clinician, path, body):
    saved = staff.post(path, json=body)
    assert saved.status_code == 200, saved.text
    row = saved.json()["information_requests"][0]
    sent = clinician.post(path, json={**body, "action": "send", "revision": row["revision"], "confirmed": True})
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "pended_info"
    return path + "/" + row["id"] + "/responses"


@pytest.mark.parametrize("account", ["nurse", "physician"])
@pytest.mark.parametrize("via_intake", [True, False])
def test_signed_request_response_and_rereview(user, sessions, account, via_intake):
    staff, clinician, provider = user("intake"), user(account), user("provider")
    original = new_case(staff)
    path = "/api/cases/" + original["id"]
    requests = path + "/information-requests"
    body = draft(original)
    inbox = "/api/cases?inbox=true"
    assert staff.post(requests, json={**body, "action": "send", "confirmed": True}).status_code == 403
    assert provider.post(requests, json=body).status_code == 403
    assert user("systemadmin").post(requests, json=body).status_code == 403
    if via_intake:
        assert staff.post(requests, json=body).status_code == 200
        assert staff.post(requests, json=body).status_code == 409
        assert clinician.get(inbox).json()["cases"][0]["id"] == original["id"]
    sign = {**body, "revision": 1 if via_intake else 0, "action": "send",
            "message": "Please attach the signed report."}
    rejected = clinician.post(requests, json=sign)
    assert rejected.status_code == 422 and rejected.json()["detail"] == "review_required"
    for invalid in (False, "true", 1):
        assert clinician.post(requests, json={**sign, "confirmed": invalid}).status_code == 422
    assert not provider.get(path).json()["information_requests"]
    assert not provider.get(inbox).json()["cases"]
    with sessions.begin() as db:
        lease = worker.claim_job(db)
    sign["confirmed"] = True
    sent = clinician.post(requests, json=sign)
    assert sent.status_code == 200
    assert clinician.post(requests, json=sign).status_code == 409
    with sessions.begin() as db:
        worker.finish_job(db, *lease, {"recommendation": "approve"})
        assert db.get(Job, lease[0]).status == "superseded"
    assert not clinician.get(inbox).json()["cases"]
    assert provider.get(inbox).json()["cases"][0]["response_due_at"]
    other = user("other-provider")
    assert not other.get(inbox).json()["cases"]
    detail = provider.get(path).json()
    assert detail["status"] == "pended_info"
    row = detail["information_requests"][0]
    assert row["message"] == sign["message"] and "sent_by" not in row
    reply = requests + "/" + row["id"] + "/responses"
    assert other.post(reply, files=attachment()).status_code == 404
    assert staff.post(reply, files=attachment()).status_code == 403
    assert provider.post(reply, data={"message": "No document"}).status_code == 422
    assert provider.post(reply, files={"file": ("bad.pdf", b"bad")}).status_code == 422
    assert staff.patch(path + "/intake-fields", json={"service_code": "OTHER"}).status_code == 409
    assert provider.post(path + "/documents", files=attachment()).status_code == 409
    decision = {"document_version": 1, "outcome": "approved", "reason": "Evidence verified manually."}
    physician = user("physician")
    assert physician.post(path + "/decisions", json=decision).status_code == 409
    result = provider.post(reply, data={"message": "Report attached."}, files=attachment())
    assert result.status_code == 202, result.text
    updated = result.json()
    assert updated["document_version"] == 2
    for key in ("id", "received_at", "due_at"):
        assert updated[key] == original[key]
    assert provider.post(reply, files=attachment()).status_code == 409
    assert physician.post(path + "/decisions", json=decision).status_code == 409
    assert not provider.get(inbox).json()["cases"]
    assert "response" not in staff.get(path).json()["information_requests"][0]
    assert worker.process_once(sessions, analyzer=lambda **kw: {"recommendation": "approve", "missing_fields": []})
    reviewed = clinician.get(path).json()
    assert reviewed["status"] == "ready"
    exchange = reviewed["information_requests"][0]
    assert exchange["response"] == "Report attached." and exchange["sent_by"] == account
    assert exchange["document_id"] == reviewed["documents"][0]["id"]
    assert physician.post(path + "/decisions", json={**decision, "document_version": 2}).status_code == 200
    history = clinician.get(path).json()["history"]
    recorded = next(event for event in history if event["outcome"] == "approved")
    assert recorded["actor"] == "physician"
    assert recorded["reason"] == decision["reason"]
    assert all("reason" not in event for event in history if event != recorded)
    assert "history" not in staff.get(path).json()
    assert staff.post(requests, json=draft(updated)).status_code == 409
    with sessions() as db:
        assert len(db.scalars(select(Document)).all()) == 1
        assert len(db.scalars(select(Job)).all()) == 2
        details = str(db.scalars(select(Audit.details)).all())
        assert "Report attached" not in details and sign["message"] not in details


@pytest.mark.parametrize("account", ["nurse", "physician"])
@pytest.mark.parametrize("via_intake", [True, False])
def test_clinical_draft_is_private_and_protected(user, account, via_intake):
    staff, clinician, provider = user("intake"), user(account), user("provider")
    case = new_case(staff)
    path = "/api/cases/" + case["id"]
    requests = path + "/information-requests"
    body = draft(case)
    if via_intake:
        assert staff.post(requests, json=body).status_code == 200
    clinical = {**body, "revision": 1 if via_intake else 0, "message": "Please document symptom duration."}
    saved = clinician.post(requests, json=clinical)
    assert saved.status_code == 200, saved.text
    row = saved.json()["information_requests"][0]
    assert row["revision"] == clinical["revision"] + 1
    assert not provider.get(path).json()["information_requests"]
    intake = staff.get(path)
    assert intake.json()["clinical_draft_pending"] is True
    assert not intake.json()["information_requests"] and clinical["message"] not in intake.text
    assert staff.post(requests, json={**body, "revision": row["revision"]}).status_code == 403
    peer = user("physician" if account == "nurse" else "nurse")
    edited = {**clinical, "revision": row["revision"], "message": "Please attach prior imaging."}
    revision = peer.post(requests, json=edited).json()["information_requests"][0]
    assert revision["id"] == row["id"] and revision["revision"] == row["revision"] + 1
    stale = {**clinical, "revision": row["revision"], "action": "send", "confirmed": True}
    assert clinician.post(requests, json=stale).status_code == 409
    send = {**edited, "revision": revision["revision"], "action": "send", "confirmed": True}
    assert peer.post(requests, json=send).status_code == 200
    assert provider.get(path).json()["information_requests"][0]["message"] == edited["message"]
    intake = staff.get(path)
    assert intake.json()["information_requests"][0]["message"] == ""
    assert edited["message"] not in intake.text


def test_edit_invalidates_old_signoff_and_new_document_supersedes_draft(user):
    staff, nurse, provider = user("intake"), user("nurse"), user("provider")
    case = new_case(staff)
    path = "/api/cases/" + case["id"]
    requests = path + "/information-requests"
    body = draft(case)
    saved = staff.post(requests, json=body).json()["information_requests"][0]
    edit = {**body, "revision": saved["revision"], "message": "Please supply the revised report."}
    updated = staff.post(requests, json=edit).json()["information_requests"][0]
    assert saved["id"] == updated["id"] and updated["revision"] == saved["revision"] + 1
    sign = {**body, "revision": saved["revision"], "action": "send", "confirmed": True}
    assert nurse.post(requests, json=sign).status_code == 409
    assert provider.post(path + "/documents", files=attachment()).status_code == 202
    assert not nurse.get(path).json()["information_requests"]
    assert not nurse.get("/api/cases?inbox=true").json()["cases"]
    assert nurse.post(requests, json={**sign, "revision": updated["revision"]}).status_code == 409


def test_unassigned_inbox_cannot_leave_a_case_waiting(user):
    staff = user("intake")
    case = staff.post("/api/intakes/json", json={
        "external_id": str(uuid4()), "provider_id": "unassigned-clinic",
    }).json()
    path = "/api/cases/" + case["id"]
    result = staff.post(path + "/information-requests", json=draft(case))
    assert result.status_code == 409
    assert result.json()["detail"] == "provider_inbox_unavailable"
    assert staff.get(path).json()["status"] == case["status"]


def test_deadlines_stale_drafts_and_optional_pdf(user, sessions):
    staff, provider = user("intake"), user("provider")
    case = new_case(staff)
    path = "/api/cases/" + case["id"] + "/information-requests"
    body = draft(case, False)
    for delta in (-1, 9):
        due = datetime.now(UTC) + timedelta(days=delta)
        assert staff.post(path, json={**body, "due_at": due.isoformat()}).status_code == 422
    assert staff.post(path, json={**body, "message": "  "}).status_code == 422
    assert staff.post(path, json={**body, "document_version": 2}).status_code == 409
    first = issue(staff, user("nurse"), path, body)
    assert provider.post(first, data={"message": "   "}).status_code == 422
    reply = provider.post(first, data={"message": "Please review SYN-MEMBER-007."})
    assert reply.status_code == 202
    assert "SYN-MEMBER-007" not in reply.text
    second = issue(staff, user("physician"), path, draft(reply.json()))
    assert provider.post(first, files=attachment()).status_code == 409
    assert provider.post(second, files=attachment()).status_code == 202
    third = issue(staff, user("nurse"), path, draft({"document_version": 3}))
    assert provider.post(third, files=attachment()).status_code == 409
    with sessions() as db:
        record = db.get(Case, case["id"])
        assert record.status == "pended_info" and record.document_version == 3
