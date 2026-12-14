"""Reviewer notes are private to reviewers and independent of case decisions."""

from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database.models import Analysis, Audit, Case, Decision, Job, ReviewerNote


def create_case(client, member_id):
    response = client.post("/api/intakes/json", json={
        "external_id": str(uuid4()), "provider_id": "provider-demo",
        "member_id": member_id, "service_code": "SYN-SVC-001",
    })
    assert response.status_code == 202, response.text
    return response.json()["id"]


@pytest.fixture
def case_id(user):
    return create_case(user("intake"), "SYN-MEMBER-007")


def test_reviewers_share_append_only_notes_within_one_case(user, case_id):
    path = f"/api/cases/{case_id}/reviewer-notes"
    nurse = user("nurse")
    physician = user("second-physician")
    assert nurse.get(path).json() == {"notes": []}
    notes = []
    for client, account, role, text in [
        (nurse, "nurse", "nurse", "check supporting evidence"),
        (physician, "second-physician", "physician", "reviewed the evidence"),
    ]:
        response = client.post(path, json={"text": f"  {text}\n"})
        assert response.status_code == 200, response.text
        note = response.json()
        assert note["account"] == account
        assert note["role"] == role
        assert note["text"] == text
        notes.append(note)
    assert notes[0]["id"] != notes[1]["id"]
    assert datetime.fromisoformat(notes[0]["created_at"]) <= datetime.fromisoformat(notes[1]["created_at"])
    url = f"{path}/{notes[0]['id']}"
    assert nurse.patch(url, json={"text": "changed"}).status_code in {404, 405}
    assert physician.delete(url).status_code in {404, 405}
    assert nurse.get(path).json() == physician.get(path).json() == {"notes": notes}
    other_id = create_case(user("intake"), "SYN-MEMBER-008")
    assert nurse.get(f"/api/cases/{other_id}/reviewer-notes").json() == {"notes": []}


def test_merged_case_keeps_original_note_and_shares_followups(user, sessions, case_id):
    other_id = create_case(user("intake"), "SYN-MEMBER-008")
    original = f"/api/cases/{case_id}/reviewer-notes"
    destination = f"/api/cases/{other_id}/reviewer-notes"
    nurse = user("nurse")
    first = nurse.post(original, json={"text": "before merge"}).json()
    with sessions.begin() as db:
        db.get(Case, case_id).merged_into = other_id
    second = nurse.post(original, json={"text": "after merge"}).json()
    assert nurse.get(destination).json() == nurse.get(original).json() == {"notes": [first, second]}
    with sessions() as db:
        assert db.get(ReviewerNote, first["id"]).case_id == case_id
        assert db.get(ReviewerNote, second["id"]).case_id == other_id


def test_notes_are_masked_at_rest_and_excluded_from_audit_and_case_review(user, sessions, case_id):
    path = f"/api/cases/{case_id}"
    physician = user("physician")
    before = physician.get(path).json()
    jobs = select(Job.id).where(Job.case_id == case_id)
    with sessions() as db:
        original_jobs = set(db.scalars(jobs))
    identifiers = ["SYN-MEMBER-007", "provider-demo", "test@example.invalid"]
    text = "Wound Care requested. " + ", ".join(identifiers)
    response = physician.post(path + "/reviewer-notes", json={"text": text})
    assert response.status_code == 200, response.text
    note = response.json()
    assert "Wound Care requested." in note["text"]
    assert "[redacted]" in note["text"]
    assert all(value not in note["text"] for value in identifiers)
    assert user("nurse").get(path + "/reviewer-notes").json() == {"notes": [note]}
    detail = physician.get(path)
    assert "Wound Care requested." not in detail.text
    addition, = [entry for entry in detail.json()["history"] if entry["event"] == "reviewer_note_add"]
    assert set(addition) == {"event", "actor", "at", "outcome"}
    assert addition["actor"] == "physician"
    assert addition["outcome"] == "allowed"
    assert datetime.fromisoformat(addition["at"])
    with sessions() as db:
        assert db.get(ReviewerNote, note["id"]).text == note["text"]
        case = db.get(Case, case_id)
        assert case.status == before["status"]
        assert case.document_version == before["document_version"]
        assert set(db.scalars(jobs)) == original_jobs
        for model in (Analysis, Decision):
            assert db.scalar(select(model.id).where(model.case_id == case_id)) is None
        events = db.scalars(select(Audit).where(Audit.case_id == case_id)).all()
        assert any(event.action == "reviewer_note_add" and event.actor_id == "physician" for event in events)
        assert any(event.action == "reviewer_notes_view" and event.actor_id == "nurse" for event in events)
        for event in events:
            assert "Wound Care requested." not in str(event.details)
            assert "test@example.invalid" not in str(event.details)


@pytest.mark.parametrize("account", ["provider", "intake", "systemadmin"])
def test_non_reviewers_cannot_read_or_append(user, case_id, account):
    path = f"/api/cases/{case_id}/reviewer-notes"
    client = user(account)
    assert client.get(path).status_code == 403
    assert client.post(path, json={"text": "private"}).status_code == 403
    nurse = user("nurse")
    assert nurse.get(path).json() == {"notes": []}
    history = nurse.get(f"/api/cases/{case_id}").json()["history"]
    assert all(entry["event"] != "reviewer_note_add" for entry in history)


def test_notes_require_an_existing_case(user):
    path = f"/api/cases/{uuid4()}/reviewer-notes"
    nurse = user("nurse")
    assert nurse.get(path).status_code == 404
    assert nurse.post(path, json={"text": "unknown case"}).status_code == 404


def test_note_validation_and_server_owned_identity(user, case_id):
    path = f"/api/cases/{case_id}/reviewer-notes"
    nurse = user("nurse")
    for payload in [
        {}, {"text": " \n "}, {"text": "x" * 2001},
        {"text": "spoof", "account": "physician", "role": "physician"},
    ]:
        assert nurse.post(path, json=payload).status_code == 422
    assert nurse.get(path).json() == {"notes": []}
    for size in (1, 2000):
        assert nurse.post(path, json={"text": "x" * size}).status_code == 200
