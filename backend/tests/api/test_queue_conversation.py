"""Queue questions exercise the complete authenticated path against a synthetic clock."""

from datetime import UTC, datetime, timedelta
import json

import pytest

from app.agents.copilot import queue
from app.database.models import Case
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient


@pytest.fixture
def conversation(sessions, monkeypatch, user):
    clock = [datetime(2026, 12, 15, 8, tzinfo=UTC)]
    monkeypatch.setattr(queue, "now", lambda: clock[0])
    with sessions.begin() as db:
        for key, code, hours, urgency in [
            ("A", "001", 144, "standard"), ("B", "002", 146, "standard"),
            ("C", "011", 155, "expedited"), ("D", "001", 142, "expedited"),
        ]:
            db.add(Case(id=key, provider_id="provider-demo", service_code="SYN-SVC-" + code,
                        urgency=urgency, deadline_at=clock[0] + timedelta(hours=hours),
                        received_at=clock[0] - timedelta(days=7 if key == "D" else 0)))

    calls = []
    replies = []

    def model(self, route, body, **kwargs):
        calls.append(json.loads(body["messages"][1]["content"]))
        assert "provider-demo" not in str(calls)
        if not replies:
            raise AnalysisUnavailable("test outage")
        return {"message": {"content": json.dumps(replies.pop(0))}}

    monkeypatch.setattr(OllamaClient, "_post", model)
    client = user("provider")

    def ask(text, previous=None, *, answer=None, account=None, zone="Asia/Kolkata", next_page=False):
        if answer is not None:
            replies.append(answer)
        result = (account or client).post("/api/copilot", json={
            "scope": "queue", "question": text, "previous": previous, "timezone": zone, "next_page": next_page,
        })
        assert result.status_code == 200
        return result.json()

    return ask, clock, calls


def ids(result):
    return [link["id"] for link in result["links"]]


QUESTION = "Which cases have 6d left before deadline"


def tool(action="search", follow_up=False, **filters):
    return {"action": action, "follow_up": follow_up, **filters}


SIX_DAYS = tool(deadline={"op": "display", "value": 6})


def test_browser_india_timezone(conversation):
    ask, _, _ = conversation
    first = ask("Which cases are overdue?", zone="Asia/Calcutta", answer=tool(deadline={"op": "overdue"}))
    assert first["mode"] == "agent" and not ids(first)
    second = ask(QUESTION, first["context"], zone="Asia/Calcutta", answer=SIX_DAYS)
    assert ids(second) == ["A", "B", "C"]
    assert "Asia/Kolkata" in second["answer"]


def test_conversation(conversation):
    ask, clock, calls = conversation
    first = ask(QUESTION, answer=SIX_DAYS)
    assert first["mode"] == "agent" and ids(first) == ["A", "B", "C"]
    assert "6d" in first["answer"] and all("6d" in link["label"] for link in first["links"])
    clock[0] += timedelta(minutes=5)
    mri = ask("Only MRI cases", first["context"], answer=tool(follow_up=True, service="MRI"))
    assert ids(mri) == ["A", "C"]
    assert calls[-1] == {"question": "Only MRI cases"}
    counted = ask("How many?", mri["context"], answer=tool("count", True))
    assert counted["answer"].startswith("2 open") and not counted["links"]
    earliest = ask("Show me the earliest one", counted["context"], answer=tool("search", True, limit=1))
    assert ids(earliest) == ["A"] and earliest["more"]
    page = ask("Next page", earliest["context"], next_page=True)
    assert page["mode"] == "page" and ids(page) == ["C"] and not page["more"] and len(calls) == 4
    fresh = ask("Which cases are due within 6 days?", page["context"],
                answer=tool(deadline={"op": "within", "value": 6}))
    assert ids(fresh) == ["D", "A"]
    grouped = ask("How many cases did we receive this week by status?", counted["context"],
                  answer=tool("group", received="this_week", group_by="status"))
    assert "Received · 3 (100.0%)" in grouped["answer"] and "MRI" not in grouped["answer"]


def test_no_local_guess_or_broadening(conversation):
    ask, _, _ = conversation
    first = ask(QUESTION, answer=SIX_DAYS)
    for text, action in [("Cases with 6d left in ward X", "unsupported"),
                         ("Which cases have 6d and 8d left?", "clarify"), ("Assigned to Dr X", "unsupported")]:
        invalid = ask(text, first["context"], answer=tool(action))
        assert invalid["mode"] == "clarify" and not invalid["links"] and invalid["context"] == first["context"]
    rejected = ask(QUESTION, answer=tool("unsupported"))
    assert not rejected["links"] and rejected["mode"] == "clarify"
    unavailable = ask(QUESTION, first["context"])
    assert unavailable["mode"] == "fallback" and not unavailable["links"]
    assert unavailable["context"] == first["context"]
    assert not ask("Which cases have 9d left?", answer=tool(deadline={"op": "display", "value": 9}))["links"]


def test_context_scoped_to_login(conversation, user):
    ask, clock, calls = conversation
    previous = ask(QUESTION, answer=SIX_DAYS)["context"]
    for invalid in [previous + "!", "untrusted", previous.replace("6", "1")]:
        assert not ask("How many?", invalid)["context"]
    assert not ask("How many?", previous, account=user("provider"))["context"]
    assert not ask("How many?", previous, account=user("other-provider"))["context"]
    assert not ask(QUESTION, zone="../invalid")["context"]
    clock[0] += timedelta(minutes=31)
    assert not ask("How many?", previous)["context"]
    assert len(calls) == 1


def test_aggregate_and_compare(conversation):
    ask, _, _ = conversation
    grouped = ask("Count cases by status", answer=tool("group", group_by="status"))
    assert "Received · 4 (100.0%)" in grouped["answer"]
    comparison = ask("This week vs last week", answer=tool("compare", received="this_week"))
    assert "Change +2" in comparison["answer"] and "200.0%" in comparison["answer"]
    parsed = ask("Break down incoming MRI requests by urgency this week", answer=tool(
        "group", service="MRI", group_by="urgency", received="this_week",
    ))
    assert "Expedited · 1 (50.0%)" in parsed["answer"] and "Standard · 1 (50.0%)" in parsed["answer"]


def test_calendar_slots(conversation):
    ask, _, calls = conversation
    text = "Received from 2026-12-14 through 2026-12-15"
    result = ask(text, answer=tool(received="range", start="D1", end="D2"))
    assert len(result["links"]) == 3
    assert "2026-12" not in str(calls)
    assert "D1" in calls[0]["question"]
    assert ask(text, answer=tool(received="range", start="D1", end="D3"))["mode"] == "clarify"
    assert not ask(text, answer=tool())["links"]
    assert ids(ask("Due on 2026-12-21", answer=tool(deadline={"op": "date", "date": "D1"}))) == ["D", "A", "B"]
