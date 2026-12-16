"""Synthetic Copilot contracts. Never use a real key or connect to the network."""

from datetime import date, timedelta
import json

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agents.copilot.model import LocalCopilot, copilot_model
from app.agents.copilot.queue_plan import Change
from app.database.models import Analysis, Audit, Case, Document, Patient, PolicyVersion, now
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient


@pytest.fixture
def responses(monkeypatch):
    client = httpx.Client
    requests = []
    outputs = []

    def handle(request):
        assert str(request.url) == "https://api.openai.com/v1/responses"
        body = json.loads(request.content)
        assert body["store"] is False
        if body["tools"]:
            assert body["tool_choice"] == "required" and body["parallel_tool_calls"] is False
            assert all(tool["strict"] for tool in body["tools"])
        else:
            assert body["text"]["format"]["strict"]
        assert "example.org" not in body["input"]
        assert "SYN-MEMBER-007" not in body["input"]
        requests.append(body)
        result = outputs.pop(0)
        if isinstance(result, int):
            return httpx.Response(result)
        message = ({"type": "function_call", "name": "search_cases", "arguments": json.dumps(result)}
                   if body["tools"] else {"type": "message", "role": "assistant",
                                         "content": [{"type": "output_text", "text": json.dumps(result)}]})
        return httpx.Response(200, json={
            "status": "completed", "usage": {"input_tokens": 21, "output_tokens": 7},
            "output": [message],
        })

    def transport(**kwargs):
        return client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", transport)
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("POLICYLENS_COPILOT_PROVIDER", "openai")
    return requests, outputs


def test_privacy_failure_stops_before_openai(user, responses, monkeypatch):
    requests, _ = responses

    def offline(*args):
        raise SQLAlchemyError("unavailable")

    monkeypatch.setattr("app.agents.copilot.model.load_names", offline)
    result = user("provider").post("/api/copilot", json={
        "scope": "queue", "question": "Only Wound Care for Jane Doe",
    }).json()
    assert result["mode"] == "fallback" and not result["links"]
    assert not requests


def test_names_masked_before_request_and_again_in_evidence(user, sessions, responses, monkeypatch):
    requests, outputs = responses
    with sessions.begin() as db:
        for first, last in (("Example", "Patient"), ("Example", "Worker")):
            db.add(Patient(id=last, first_name=first, last_name=last,
                           birth_date=date(1980, 1, 1), gender="F"))
    monkeypatch.setattr(OllamaClient, "_post", lambda *a, **kw: pytest.fail("Ollama call"))
    outputs.append(Change(action="search", follow_up=False).model_dump(exclude={"action"}))
    result = user("nurse").post("/api/copilot", json={
        "scope": "queue", "question": "Filter Wound Care cases for example patient and Example Worker",
    }).json()
    assert result["mode"] == "agent"
    assert json.loads(requests[0]["input"])["question"] == "Filter Wound Care cases for [redacted] and [redacted]"
    with sessions() as db:
        model = copilot_model({}, db)
        payload = model._prepare_payload({
            "previous": {"terms": ["Example Patient"]},
            "sources": [{"text": "Example Worker at test@example.org"}],
        })
    assert payload["previous"]["terms"] == ["[redacted]"]
    assert payload["sources"][0]["text"] == "[redacted] at [redacted]"


def test_wound_care_follow_up_preserves_service_and_deadline(user, sessions, responses):
    requests, outputs = responses
    with sessions.begin() as db:
        db.add(Patient(id="synthetic", first_name="Jane", last_name="Doe",
                       birth_date=date(1980, 1, 1), gender="F"))
        for key, code, hours in [("W1", "009", 150), ("W2", "009", 151),
                                 ("W3", "009", 48), ("M1", "001", 150)]:
            db.add(Case(id=key, provider_id="provider-demo", service_code="SYN-SVC-" + code,
                        deadline_at=now() + timedelta(hours=hours)))
    client = user("provider")

    def ask(question, previous=None, **filters):
        outputs.append(Change(action="search", follow_up=bool(previous), **filters).model_dump(exclude={"action"}))
        return client.post("/api/copilot", json={
            "scope": "queue", "question": question, "previous": previous,
        }).json()

    first = ask("Which cases have 6d left before deadline?", deadline={"op": "display", "value": 6})
    assert len(first["links"]) == 3
    second = ask("Only Wound Care case", first["context"], service="Wound Care")
    wire = json.loads(requests[-1]["input"])
    assert wire["question"] == "Only Wound Care case"
    assert wire["prior_filters"]["deadline"] == {"op": "display", "value": 6}
    assert [item["id"] for item in second["links"]] == ["W1", "W2"]
    ask("Only Lumbar MRI for Jane Doe, reviewer@example.org", second["context"], service="Lumbar MRI")
    masked = json.loads(requests[-1]["input"])["question"]
    assert "Only Lumbar MRI" in masked and "Jane" not in masked and "Doe" not in masked


@pytest.mark.parametrize("scope,tool", [
    ("queue", "priority"), ("operations", "trend"), ("library", "search"), ("policy", "coverage"),
])
def test_workspace_openai(user, sessions, responses, monkeypatch, scope, tool):
    monkeypatch.setattr("app.services.operations.ollama_online", lambda: True)
    requests, outputs = responses
    if scope == "queue":
        outputs.append(Change(action="search", follow_up=False).model_dump(exclude={"action"}))
    else:
        outputs.extend([{"tool": tool, "terms": [], "status": ""}, {"lines": [1]}])
    body = {"scope": scope, "question": "Summarize for reviewer@example.org"}
    if scope == "policy":
        with sessions.begin() as db:
            db.add(PolicyVersion(id="internal-key", filename="training.pdf", data=b"", definition={
                "scope": "Demo coverage", "service_codes": ["MRI-42"],
            }))
        body["policy_id"] = "internal-key"
    client = user("nurse" if scope == "queue" else "systemadmin")
    result = client.post("/api/copilot", json=body).json()
    assert result["provider"] == "openai" and result["mode"] == "agent"
    expected = 1 if scope == "queue" else 2
    assert len(requests) == expected
    assert "internal-key" not in str(requests)
    with sessions() as db:
        details = db.scalar(select(Audit).where(Audit.action == "workspace_copilot")).details
        assert details["openai_requests"] == expected and details["prompt_eval_count"] == 21 * expected
        assert "reviewer" not in str(details)


def test_case_openai(user, responses):
    requests, outputs = responses
    outputs.append({"tools": ["case_info"]})
    case = user("intake").post("/api/intakes/json", json={
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    }).json()
    result = user("nurse").post(f"/api/cases/{case['id']}/copilot", json={
        "question": "What is this case about?", "previous": "Status for SYN-MEMBER-007?",
    }).json()
    assert result["provider"] == "openai" and "SYN-SVC-001" in result["answer"]
    assert len(requests) == 1


def test_case_evidence_stays_scoped(user, sessions, responses, monkeypatch):
    requests, outputs = responses
    outputs.extend([{"tools": ["search_evidence"]}, {"relevant_sources": [1], "exact_answer": ""}])
    case = user("intake").post("/api/intakes/json", json={
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    }).json()
    with sessions.begin() as db:
        doc = Document(case_id=case["id"], version=1, filename="a.pdf", data=b"demo", sha256="a"*64)
        db.add(doc)
        db.flush()
        doc_id = doc.id
        db.add(Analysis(case_id=case["id"], document_version=1, result={"pages": [
            {"document_id": doc_id, "page": 2, "text": "Physical therapy continued for six weeks."},
            {"document_id": "foreign", "page": 1, "text": "Other case."},
        ]}))

    def embed(self, route, body, **kwargs):
        assert route == "/api/embed"
        return {"embeddings": [[1.0, 0.0] for _ in body["input"]]}

    monkeypatch.setattr(OllamaClient, "_post", embed)
    result = user("nurse").post(f"/api/cases/{case['id']}/copilot", json={
        "question": "How long did physical therapy last?",
    }).json()
    assert result["provider"] == "openai" and "six weeks" in result["answer"]
    assert result["citations"][0]["document_id"] == doc_id
    assert len(requests) == 2
    assert all(value not in str(requests) for value in (doc_id, case["id"], "Other case."))


@pytest.mark.parametrize("failure", [400, 403, {"tool": "invalid"}])
def test_no_replay(user, responses, failure, monkeypatch):
    monkeypatch.setattr(OllamaClient, "_post", lambda *a, **kw: pytest.fail("Unexpected local call"))
    requests, outputs = responses
    outputs.append(failure)
    result = user("provider").post("/api/copilot", json={"scope": "queue", "question": "Open cases?"})
    assert result.json()["mode"] == "fallback"
    assert len(requests) == 1


@pytest.mark.parametrize("failure", [401, 408, 429, 500, 503])
def test_queue_local_retry(user, sessions, responses, failure, monkeypatch):
    requests, outputs = responses
    outputs.append(failure)
    local = []

    def answer(self, route, body, **kwargs):
        assert route == "/api/chat"
        local.append(body["messages"][-1]["content"])
        return {"message": {"content": Change(action="search", follow_up=False).model_dump_json()}}

    monkeypatch.setattr(OllamaClient, "_post", answer)
    result = user("provider").post("/api/copilot", json={
        "scope": "queue", "question": "Open cases for test@example.org?",
    }).json()
    assert result["mode"] == "agent" and result["provider"] == "ollama"
    assert result["fallback_reason"] == f"http_{failure}"
    assert len(requests) == 1 and local == [requests[0]["input"]]
    with sessions() as db:
        event = db.scalar(select(Audit).where(Audit.action == "workspace_copilot"))
        assert event.details["fallback_reason"] == result["fallback_reason"]
        assert event.details["provider"] == "ollama"


@pytest.mark.parametrize("failure", [401, 403, 429, 503, "timeout", "partial"])
def test_sdk_case_fallback(user, responses, monkeypatch, failure):
    from openai import APIStatusError
    from app.agents.copilot import sdk

    calls = []
    async def fake(client, remote, ctx, content, descriptions):
        calls.append((remote, content))
        if remote:
            if failure == "partial":
                ctx.accept("case_info", "case_info")
            if failure in ("timeout", "partial"):
                raise TimeoutError()
            response = httpx.Response(failure, request=httpx.Request("POST", "https://example.invalid"))
            raise APIStatusError("offline", response=response, body=None)
        ctx.accept("case_info", "case_info")

    monkeypatch.setenv("POLICYLENS_COPILOT_ENGINE", "agents_sdk")
    monkeypatch.setattr(sdk, "run", fake)
    case = user("intake").post("/api/intakes/json", json={
        "member_id": "SYN-MEMBER-007", "service_code": "SYN-SVC-001",
    }).json()
    result = user("nurse").post(f"/api/cases/{case['id']}/copilot", json={
        "question": "What is this case about?",
    }).json()
    if failure in (403, "partial"):
        assert len(calls) == 1 and result["mode"] == "fallback"
    else:
        assert [remote for remote, _ in calls] == [True, False]
        assert calls[0][1] == calls[1][1]
        assert result["mode"] == "agent" and result["provider"] == "ollama"
        assert result["fallback_reason"] == ("timeout" if failure == "timeout" else f"http_{failure}")


def test_worker_cannot_enable_chat(monkeypatch, sessions):
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    monkeypatch.delenv("POLICYLENS_COPILOT_PROVIDER", raising=False)
    with sessions() as db:
        assert type(copilot_model({}, db)) is LocalCopilot
    monkeypatch.setenv("POLICYLENS_COPILOT_PROVIDER", "openai")
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "0")
    with sessions() as db:
        assert type(copilot_model({}, db)) is LocalCopilot
