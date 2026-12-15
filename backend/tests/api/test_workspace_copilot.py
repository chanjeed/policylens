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
        if "lines" in payload:
            result = {"lines": [1] if tool == "criteria" else [line["number"] for line in payload["lines"]]}
        else:
            assert tool in payload["tools"]
            # Reproduce actual planner noise from local inference.
            terms = ["Requirements", "documents", "source pages"] if tool == "criteria" else []
            result = {"tool": tool, "terms": ids if scope == "library" else terms,
                      "expedited": tool == "risk", "status": ""}
        return {"message": {"content": json.dumps(result)}}

    if not os.getenv("LIVE_COPILOT"):
        monkeypatch.setattr(OllamaClient, "_post", post)
    client = user("provider" if scope == "queue" else "systemadmin")
    result = ask(client, scope, question).json()
    assert result["mode"] == "agent", result
    assert expected in result["answer"], result
    assert json.loads(result["context"])["tool"] == tool
    assert [link["id"] for link in result["links"]] == ids


def test_follow_up(sample, user, monkeypatch):
    def post(self, route, body, **kwargs):
        payload = json.loads(body["messages"][1]["content"])
        if "lines" in payload:
            result = {"lines": [1]}
        else:
            assert payload["previous"]["tool"] == "overdue"
            result = {**payload["previous"], "tool": "priority", "expedited": True}
        return {"message": {"content": json.dumps(result)}}

    if not os.getenv("LIVE_COPILOT"):
        monkeypatch.setattr(OllamaClient, "_post", post)
    previous = json.dumps({"tool": "overdue", "expedited": False, "status": "", "terms": []})
    result = ask(user("provider"), "queue", "Of those, only the expedited ones please", previous).json()
    assert "1 open expedited case overdue" in result["answer"], result


def test_permissions_and_failure(sample, user, monkeypatch):
    def unavailable(*args, **kwargs):
        raise AnalysisUnavailable("offline")

    monkeypatch.setattr(OllamaClient, "_post", unavailable)
    for scope in ("operations", "library", "policy"):
        assert ask(user("nurse"), scope, "Help").status_code == 403
    assert ask(user("systemadmin"), "queue", "Help").status_code == 403
    assert ask(user("provider"), "queue", "Help").json() == {
        "mode": "fallback", "answer": "", "links": [], "context": "",
    }


@pytest.mark.parametrize("tool,lines", [("backlog", [1]), ("priority", [99]), ("priority", [])])
def test_invalid_model_output_is_not_shown(sample, user, monkeypatch, tool, lines):
    def post(self, route, body, **kwargs):
        payload = json.loads(body["messages"][1]["content"])
        result = {"lines": lines} if "lines" in payload else {
            "tool": tool, "expedited": False, "terms": [], "status": "",
        }
        return {"message": {"content": json.dumps(result)}}

    monkeypatch.setattr(OllamaClient, "_post", post)
    result = ask(user("provider"), "queue", "Prioritize open cases").json()
    assert result["mode"] == "fallback"
    assert not result["links"] and not result["answer"]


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
