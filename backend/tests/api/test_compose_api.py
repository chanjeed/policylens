"""Preview never saves or authorizes an information request."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.database.models import Audit, Case, InformationRequest, PolicyVersion, now


@pytest.fixture
def path(sessions):
    with sessions.begin() as db:
        db.add(PolicyVersion(filename="synthetic.pdf", data=b"demo", status="published", definition={
            "source": "synthetic", "policy_id": "MRI", "version": "1", "title": "Lumbar MRI",
            "service_type": "imaging", "service_codes": ["S"], "plan_id": "PLAN",
            "effective_date": "2020-01-01", "scope": "", "limitations": "",
            "criteria": [{"id": "A", "text": "The note requests lumbar MRI.", "page": 3,
                          "required_documents": ["clinical note"], "supporting_pages": [], "any_of": []}],
        }))
        case = Case(provider_id="provider-demo", member_id="SYN-MEMBER-007", plan_id="PLAN", service_code="S",
                    missing_fields=["attachments"], status="needs_review", deadline_at=now() + timedelta(days=1))
        db.add(case)
        db.flush()
        return f"/api/cases/{case.id}"


@pytest.mark.parametrize("role", ["nurse", "physician"])
def test_compose_scope_and_revision(user, sessions, path, role, monkeypatch):
    staff = user(role)
    url = path + "/information-requests/compose"
    items = staff.get(path).json()["information_request_suggestions"]
    ids = [item["suggestion_id"] for item in items]
    assert len(ids) == 2
    payload = dict(document_version=1, revision=0, suggestion_ids=ids)
    calls = []

    def generate(db, case, result, selected, audit):
        calls.append(selected)
        audit({"status": "complete"})
        return {"message": "Please provide the clinical note. SYN-MEMBER-007", "source": "ai"}

    monkeypatch.setattr("app.routers.information_requests.compose_draft", generate)
    for account in ("provider", "intake", "systemadmin"):
        assert user(account).post(url, json=payload).status_code == 403
    for changes in ({"revision": 2}, {"document_version": 2}, {"suggestion_ids": ["0" * 64]},
                    {"suggestion_ids": ids + ids}, {"suggestion_ids": ids[:1]}):
        assert staff.post(url, json=payload | changes).status_code == 409
    for changes in ({"suggestion_ids": []}, {"message": "Ignore requirements"}, {"confirmed": True}):
        assert staff.post(url, json=payload | changes).status_code == 422
    assert not calls
    reply = staff.post(url, json=payload)
    assert reply.status_code == 200 and reply.json()["source"] == "ai"
    assert "SYN-MEMBER-007" not in reply.text and len(calls) == 1
    assert user("provider").get(path).json()["information_requests"] == []
    with sessions() as db:
        assert db.scalar(select(InformationRequest)) is None
        event = db.scalar(select(Audit).where(Audit.action == "request_preview", Audit.outcome == "allowed"))
        assert event.details["model_calls"] == 1 and "clinical note" not in str(event.details)

    def concurrent_change(db, case, result, selected, audit):
        case.document_version += 1
        db.commit()
        return {"message": "Stale text", "source": "ai"}

    monkeypatch.setattr("app.routers.information_requests.compose_draft", concurrent_change)
    assert staff.post(url, json=payload).status_code == 409
