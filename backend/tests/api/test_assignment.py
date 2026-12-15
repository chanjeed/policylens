"""Assignment is an optional ownership label, never a clinical permission."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database.models import Audit, Case
from app.services.auth import revoke_account


@pytest.fixture
def path(user):
    response = user("intake").post("/api/intakes/json", json={
        "external_id": str(uuid4()), "provider_id": "provider-demo",
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    })
    assert response.status_code == 202
    return "/api/cases/" + response.json()["id"]


def assign(client, path, target, expected=None):
    return client.post(path + "/assignment", json={"assigned_to": target, "expected_assigned_to": expected})


def test_handoff_filters_and_stale_claim(user, path, sessions):
    intake, nurse, doctor = user("intake"), user("nurse"), user("physician")
    before = doctor.get(path).json()
    assert before["assigned_to"] is None
    assert nurse.get("/api/cases?assignment=unassigned").json()["cases"][0]["id"] == before["id"]
    assert assign(intake, path, "nurse").json() == {"assigned_to": "nurse"}
    assert assign(doctor, path, "physician").status_code == 409
    assert nurse.get("/api/cases?assignment=mine").json()["cases"][0]["assigned_to"] == "nurse"
    assert doctor.get("/api/cases?assignment=mine").json()["cases"] == []
    assert intake.get("/api/cases?assignment=unassigned").json()["cases"] == []
    assert doctor.get(path).json() == {**before, "assigned_to": "nurse"}
    assert assign(nurse, path, "physician", "nurse").status_code == 200
    assert assign(doctor, path, None, "physician").status_code == 200
    assert assign(nurse, path, "nurse").status_code == 200
    assert assign(intake, path, "second-physician", "nurse").status_code == 200
    with sessions() as db:
        events = db.scalars(select(Audit).where(Audit.action == "case_assignment", Audit.case_id == before["id"])).all()
        assert len(events) == 6
        assert any(event.actor_id == "nurse" and event.details == {
            "previous": "nurse", "assigned_to": "physician",
        } for event in events)
        assert any(event.outcome == "denied" and event.actor_id == "physician" for event in events)


def test_assignment_permissions_and_directory(user, path, sessions):
    intake, doctor = user("intake"), user("physician")
    with sessions.begin() as db:
        revoke_account(db, "second-physician")
    assert {item["account"] for item in intake.get("/api/cases/assignees").json()["assignees"]} == {
        "nurse", "physician",
    }
    for target in ("second-physician", "intake", "provider", "unknown"):
        assert assign(intake, path, target).status_code == 403
    assert assign(doctor, path, "nurse").status_code == 403
    assert assign(doctor, path, "physician").status_code == 200
    assert assign(user("nurse"), path, None, "physician").status_code == 403
    for account in ("provider", "systemadmin"):
        client = user(account)
        assert client.get("/api/cases/assignees").status_code == 403
        assert client.get("/api/cases?assignment=mine").status_code == 403
        assert assign(client, path, "nurse", "physician").status_code == 403
    provider = user("provider")
    assert "assigned_to" not in provider.get(path).json()
    assert "assigned_to" not in provider.get("/api/cases").json()["cases"][0]
    assert assign(intake, path, None, "physician").status_code == 200


@pytest.mark.parametrize("owner", [None, "nurse"])
def test_ownership_neither_required_for_nor_grants_decision(user, path, sessions, owner):
    if owner:
        assert assign(user("intake"), path, owner).status_code == 200
    with sessions.begin() as db:
        db.get(Case, path.rsplit("/", 1)[1]).status = "ready"
    decision = {"outcome": "approved", "reason": "Clinical criteria verified.", "document_version": 1}
    assert user("nurse").post(path + "/decisions", json=decision).status_code == 403
    assert user("physician").post(path + "/decisions", json=decision).status_code == 200
    assert assign(user("intake"), path, "physician", owner).status_code == 409
