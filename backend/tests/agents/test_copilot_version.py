"""Evidence must match the document version visible to the reviewer."""

import pytest

from app.database.models import Analysis, Case
from app.libs.ai.model_client import OllamaClient
from app.workflows import copilot


@pytest.fixture
def case_id(user):
    return user("intake").post("/api/intakes/json", json={
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    }).json()["id"]


@pytest.mark.parametrize("suffix", ["", "/stream"])
def test_stale_view_rejected_before_model_call(user, case_id, sessions, monkeypatch, suffix):
    with sessions.begin() as db:
        db.get(Case, case_id).document_version += 1
    monkeypatch.setattr(copilot, "run", lambda *a, **kw: pytest.fail("Unexpected model call"))
    response = user("nurse").post(f"/api/cases/{case_id}/copilot{suffix}", json={
        "question": "Which criteria are met?", "document_version": 1,
    })
    assert response.status_code == 409
    assert response.json()["detail"] == "case_changed"


@pytest.mark.parametrize("change_version", [True, False])
def test_stream_discards_evidence_if_review_changes(user, case_id, sessions, monkeypatch, change_version):
    def run(*args, **kwargs):
        with sessions.begin() as db:
            if change_version:
                db.get(Case, case_id).document_version += 1
            else:
                db.add(Analysis(case_id=case_id, document_version=1, result={}))
        return "case_evidence", "Outdated answer", [{"text": "Outdated citation"}]

    monkeypatch.setattr(copilot, "run", run)
    response = user("nurse").post(f"/api/cases/{case_id}/copilot/stream", json={
        "question": "Which criteria are met?", "document_version": 1,
    })
    assert 'event: error\ndata: {"status": 409}' in response.text
    assert "Outdated" not in response.text and "event: result" not in response.text


def test_reanalysis_never_reads_prior_checklist(user, case_id, sessions, monkeypatch):
    with sessions.begin() as db:
        db.add(Analysis(case_id=case_id, document_version=1, result={
            "criteria": [{"description": "Old criterion", "status": "met"}],
        }))
        db.get(Case, case_id).document_version += 1
    monkeypatch.setattr(OllamaClient, "choose_tools", lambda *a, **kw: ["review_criteria"])
    response = user("nurse").post(f"/api/cases/{case_id}/copilot", json={
        "question": "Which criteria are met?", "document_version": 2,
    })
    assert response.status_code == 200
    assert "unavailable" in response.json()["answer"]
    assert "Old criterion" not in response.text and response.json()["citations"] == []
