import json
import os

import pytest
from sqlalchemy import select

from app.libs.ai.model_client import OllamaClient
from app.database.models import Analysis, Audit, Case, Document
from app.services.policies.search import load_policies


@pytest.fixture
def packet(user, sessions):
    case = user("intake").post("/api/intakes/json", json={
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    }).json()
    with sessions.begin() as db:
        doc = Document(case_id=case["id"], version=1, filename="a.pdf", data=b"demo", sha256="a"*64)
        db.add(doc)
        db.flush()
        policy = load_policies()[0]
        db.add(Analysis(case_id=case["id"], document_version=1, result={
            "policy": {k: getattr(policy, k) for k in ("id", "version", "plan_id", "source")},
            "pages": [
                {"document_id": doc.id, "page": 2, "text": "Physical therapy continued for six weeks."},
                {"document_id": "foreign", "page": 1, "text": "Unrelated private record."},
            ],
        }))
    return "/api/cases/" + case["id"] + "/copilot"


def check_search(user, packet):
    response = user("nurse").post(packet, json={
        "question": "Search the clinical evidence. How long did physical therapy last for SYN-MEMBER-007?",
    }).json()
    assert response["mode"] == "agent", response
    assert "six weeks" in response["answer"]
    assert response["citations"][0]["page"] == 2


@pytest.mark.skipif(not os.getenv("LIVE_COPILOT"), reason="Requires local Ollama models")
def test_local_models(user, packet):
    check_search(user, packet)


def test_scoped_search(user, sessions, packet, monkeypatch):
    calls = []

    def post(self, route, body, **kwargs):
        assert "SYN-MEMBER-007" not in json.dumps(body)
        assert "Unrelated private" not in json.dumps(body)
        calls.append(route)
        if "tools" in body:
            return {"message": {"tool_calls": [{"function": {"name": "search_evidence", "arguments": {}}}]}}
        if route == "/api/embed":
            return {"embeddings": [[1.0, 0.0] for _ in body["input"]]}
        assert "policy" in body["messages"][1]["content"]
        return {"message": {"content": '{"relevant_sources":[1],"exact_answer":"Fabricated answer."}'}}

    monkeypatch.setattr(OllamaClient, "_post", post)
    assert user("provider").post(packet, json={"question": "history"}).status_code == 403
    assert not calls
    check_search(user, packet)
    assert calls.count("/api/embed") >= 2
    with sessions() as db:
        event = db.scalar(select(Audit).where(Audit.action == "copilot", Audit.outcome == "allowed"))
        assert event.details["tools"] == ["search_evidence"]
        assert "six weeks" not in str(event.details)


def test_changed_document_version_during_inference(user, packet, sessions, monkeypatch):
    def choose(*args, **kwargs):
        with sessions.begin() as db:
            db.get(Case, packet.split("/")[3]).document_version += 1
        return ["history"]

    monkeypatch.setattr(OllamaClient, "choose_tools", choose)
    result = user("nurse").post(packet, json={"question": "Show submission history"})
    assert result.status_code == 409
    assert result.json()["detail"] == "case_changed"


def test_combines_read_tools(user, packet, monkeypatch):
    monkeypatch.setattr(OllamaClient, "_post", lambda *a, **kw: {
        "message": {"tool_calls": [{"function": {"name": name, "arguments": {}}}
                                   for name in ("case_info", "history")]},
    })
    result = user("nurse").post(packet, json={"question": "Summarize this case and its history."}).json()
    assert result["mode"] == "agent"
    assert "Decision deadline" in result["answer"] and "Submission history" in result["answer"]


@pytest.mark.parametrize("name,args", [("delete_case", {}), ("history", {"case_id": "other"})])
def test_invalid_calls_fall_back(user, packet, monkeypatch, name, args):
    monkeypatch.setattr(OllamaClient, "_post", lambda *a, **kw: {
        "message": {"tool_calls": [{"function": {"name": name, "arguments": args}}]},
    })
    response = user("nurse").post(packet, json={"question": "What is this case about?"}).json()
    assert response["mode"] == "fallback"
    assert packet.split("/")[3] in response["answer"]
