"""Integration checks for PolicyLens's published API and authorization contract."""

from datetime import datetime
from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from pypdf import PdfWriter
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api_auth import revoke_account
from app.db import Base, get_session
from app.main import app
from app.models import Audit, Submission


@pytest.fixture
def sessions(monkeypatch):
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)

    def test_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    try:
        yield factory
    finally:
        app.dependency_overrides.pop(get_session)
        engine.dispose()


@pytest.fixture
def user(sessions):
    clients = []

    def login(account):
        client = TestClient(app)
        clients.append(client)
        status = client.post("/api/session", json={"account": account})
        assert status.status_code == 200, status.text
        return client

    try:
        yield login
    finally:
        for client in clients:
            client.close()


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


def test_fax_and_portal_share_case_but_keep_both_submissions(user, sessions):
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
    assert first["id"] == second["id"]
    assert first["received_at"] == second["received_at"]
    assert first["due_at"] == second["due_at"]
    with sessions() as session:
        channels = session.scalars(
            select(Submission.channel).where(Submission.case_id == first["id"])
        ).all()
        assert set(channels) == {"fax", "portal"}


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
    physician = user("physician")
    nurse = user("nurse")
    url = f"/api/cases/{case_id}/identifiers"
    assert physician.get(url).status_code == 200
    before = denial_count(sessions, actor="nurse", case_id=case_id)
    result = nurse.get(url)
    assert result.status_code == 403
    assert "SYN-MEMBER-004" not in result.text
    assert denial_count(sessions, actor="nurse", case_id=case_id) == before + 1
