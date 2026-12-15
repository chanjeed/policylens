"""Synthetic, isolated questions. LIVE_COPILOT opts into local model inference."""

from datetime import UTC, datetime, timedelta
import json
import os

import pytest

from app.database.models import Case, PolicyVersion
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient


@pytest.fixture
def sample(sessions, monkeypatch):
    monkeypatch.setattr("app.services.operations.ollama_online", lambda: True)
    with sessions.begin() as db:
        for name, owner, hours in [("late", "provider-demo", -1), ("other", "provider-other", -2),
                                   ("soon", "provider-demo", 2)]:
            db.add(Case(id=name, provider_id=owner, urgency="expedited", member_id="SYN-HIDDEN",
                        deadline_at=datetime.now(UTC) + timedelta(hours=hours)))
        for status in ("published", "draft"):
            db.add(PolicyVersion(id=status, status=status, filename="training.pdf", data=b"", definition={
                "title": "Training", "plan_id": "DEMO", "service_codes": ["MRI-42"],
                "criteria": [{"id": "C1", "text": "Therapy", "page": 2}],
                "limitations": "Adults only", "scope": "Outpatient",
            }))


def test_copilot_stream(sample, user, monkeypatch):
    def post(self, route, body, **kwargs):
        return {"message": {"content": '{"action":"count","follow_up":false}'}}
    monkeypatch.setattr(OllamaClient, "_post", post)
    client = user("provider")
    response = client.post("/api/copilot/stream", json={"scope": "queue", "question": "How many?"})
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "no-transform" in response.headers["cache-control"]
    assert [line for line in response.text.splitlines() if line.startswith("event:")] == [
        "event: started", "event: status", "event: status", "event: status", "event: result", "event: done"]
    assert "SYN-HIDDEN" not in response.text
    assert client.post("/api/copilot/stream", json={"scope":"operations","question":"What?"}).status_code == 403


def ask(client, scope, question, previous=None):
    return client.post("/api/copilot", json={
        "scope": scope, "question": question, "previous": previous,
        "policy_id": "published" if scope == "policy" else None,
    })


SUGGESTIONS = [
    ("queue", "Which cases should I review first?", "priority", "2 open", ["late", "soon"]),
    ("queue", "Which cases are overdue?", "overdue", "1 open", ["late"]),
    ("queue", "Which expedited cases are at risk?", "risk", "2 open expedited", ["late", "soon"]),
    ("library", "Show published policies", "search", "1 match", ["published"]),
    ("library", "List draft policies", "search", "1 match", ["draft"]),
    ("policy", "What does this policy cover?", "coverage", "MRI-42", []),
    ("policy", "What are the criteria?", "criteria", "p. 2 · Therapy", []),
    ("policy", "What limitations apply?", "limitations", "Adults only", []),
    ("operations", "What is the current backlog?", "backlog", "Overdue: 2", []),
    ("operations", "How is analysis volume trending?", "trend", "0 analyses completed", []),
]


@pytest.mark.parametrize("scope,question,tool,expected,ids", SUGGESTIONS)
def test_questions(sample, user, monkeypatch, scope, question, tool, expected, ids):
    def post(self, route, body, **kwargs):
        payload = json.loads(body["messages"][1]["content"])
        assert "SYN-HIDDEN" not in str(payload)
        if scope == "queue":
            result = {"action": "search", "follow_up": False, "urgency": "expedited" if tool == "risk" else None,
                      "deadline": None if tool == "priority" else {"op": tool}}
            return {"message": {"content": json.dumps(result)}}
        if "lines" in payload:
            result = {"lines": [1] if tool == "criteria" else [line["number"] for line in payload["lines"]]}
        else:
            assert tool in payload["tools"]
            # Reproduce actual planner noise from local inference.
            terms = ["Requirements", "documents", "source pages"] if tool == "criteria" else []
            result = {"tool": tool, "terms": ids if scope == "library" else terms, "status": ""}
        return {"message": {"content": json.dumps(result)}}

    if not os.getenv("LIVE_COPILOT"):
        monkeypatch.setattr(OllamaClient, "_post", post)
    client = user("provider" if scope == "queue" else "systemadmin")
    result = ask(client, scope, question).json()
    assert result["mode"] == "agent", result
    assert expected in result["answer"], result
    if scope != "queue":
        assert json.loads(result["context"])["tool"] == tool
    assert [link["id"] for link in result["links"]] == ids


def test_follow_up(sample, user, monkeypatch):
    def post(self, route, body, **kwargs):
        payload = json.loads(body["messages"][1]["content"])
        if payload["question"] == "Which cases are overdue?":
            result = {"action": "search", "follow_up": False, "deadline": {"op": "overdue"}}
        else:
            result = {"action": "search", "follow_up": True, "urgency": "expedited"}
        return {"message": {"content": json.dumps(result)}}

    if not os.getenv("LIVE_COPILOT"):
        monkeypatch.setattr(OllamaClient, "_post", post)
    client = user("provider")
    previous = ask(client, "queue", "Which cases are overdue?").json()["context"]
    result = ask(client, "queue", "Of those, only the expedited ones please", previous).json()
    assert "1 open expedited case overdue" in result["answer"], result


def test_permissions_and_failure(sample, user, monkeypatch):
    def unavailable(*args, **kwargs):
        raise AnalysisUnavailable("offline")

    monkeypatch.setattr(OllamaClient, "_post", unavailable)
    for scope in ("operations", "library", "policy"):
        assert ask(user("nurse"), scope, "Help").status_code == 403
    assert ask(user("systemadmin"), "queue", "Help").status_code == 403
    result = ask(user("provider"), "queue", "Help").json()
    assert result["mode"] == "fallback" and not result["links"] and not result["context"]
    assert "try again" in result["answer"]


@pytest.mark.parametrize("tool,lines", [("backlog", [1]), ("coverage", [99]), ("coverage", [])])
def test_invalid_model_output_is_not_shown(sample, user, monkeypatch, tool, lines):
    def post(self, route, body, **kwargs):
        payload = json.loads(body["messages"][1]["content"])
        result = {"lines": lines} if "lines" in payload else {
            "tool": tool, "terms": [], "status": "",
        }
        return {"message": {"content": json.dumps(result)}}

    monkeypatch.setattr(OllamaClient, "_post", post)
    result = ask(user("systemadmin"), "policy", "Coverage?").json()
    assert result["mode"] == "fallback"
    assert not result["links"] and "try again" in result["answer"]


def test_missing_or_changed_policy(sample, user, sessions, monkeypatch):
    client = user("systemadmin")
    assert client.post("/api/copilot", json={
        "scope": "policy", "policy_id": "missing", "question": "Coverage?",
    }).status_code == 404

    def post(self, route, body, **kwargs):
        with sessions.begin() as db:
            db.get(PolicyVersion, "published").status = "retired"
        raise AnalysisUnavailable("offline")

    monkeypatch.setattr(OllamaClient, "_post", post)
    assert ask(client, "policy", "What does this cover?").status_code == 409
