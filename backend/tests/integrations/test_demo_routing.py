"""Exercise real demo documents through retrieval with both model transports offline."""

import json

import httpx
import pytest

from app.libs.ai import openai_client
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.services.analysis.assessment import Selections
from app.services.analysis.pipeline import analyze_case
from app.services.policies.extraction_job import Upload, extraction_client
from app.database.models import now
from app.workers.model_audit import _metadata
from evals.run_quality import DATASET


@pytest.fixture
def routes(monkeypatch):
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("POLICYLENS_EMBED_BACKEND", "ollama")
    calls = []

    def local(self, route, body, **kwargs):
        calls.append(route)
        if route == "/api/embed":
            return {"embeddings": [[1., 0.] for _ in body["input"]]}
        return {"message": {"content": '{"findings":[]}'}}

    def remote(schema, **kwargs):
        calls.append("responses")
        assert "test-secret-marker" not in kwargs["content"]
        return schema(findings=[])

    monkeypatch.setattr(OllamaClient, "_post", local)
    monkeypatch.setattr(openai_client, "generate", remote)
    return calls


@pytest.mark.parametrize("altered", [False, True])
def test_demo_routes_original_and_modified_pdfs_after_masking(routes, altered):
    label = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())[0]
    data = (DATASET / label["attachment"]).read_bytes()
    if altered:
        data += b"\n% changed"
    analyze_case(
        case={"id": label["case_id"], "plan_id": label["plan_id"], "service_code": label["service_code"]},
        documents=[{"id": "test-secret-marker", "data": data, "version": 1}],
        search_mode="bm25",
    )
    assert "/api/embed" in routes
    assert [call for call in routes if call != "/api/embed"] == ["responses"]


def test_local_only_calls_and_base_profile_stay_local(routes, monkeypatch):
    client = OllamaClient()
    client.generate(Selections, instructions="test", payload={})
    monkeypatch.delenv("POLICYLENS_GENERATION_PROVIDER")
    client.generate(Selections, instructions="test", payload={}, case_assessment=True)
    assert routes == ["/api/chat", "/api/chat"]


def test_policy_masks_before_dispatch(routes):
    upload = Upload("demo", 1, b"%PDF-new-synthetic", now(), "synthetic")
    extraction_client(None, upload, None).generate(
        Selections, instructions="test", payload={"text": "test-secret-marker"},
        identifiers=("test-secret-marker",),
    )
    assert routes == ["responses"]


def test_only_eligible_failures_fall_back(routes, monkeypatch):
    def fail(*args, **kwargs):
        routes.append("responses")
        raise failure

    monkeypatch.setattr(openai_client, "generate", fail)
    client = OllamaClient(policy_extraction=True)
    failure = openai_client.OpenAIUnavailable()
    client.generate(Selections, instructions="test", payload={})
    failure = AnalysisUnavailable()
    with pytest.raises(AnalysisUnavailable):
        client.generate(Selections, instructions="test", payload={})
    assert routes == ["responses", "/api/chat", "responses"]


@pytest.mark.parametrize("failure", [401, 408, 429, 503, "timeout", "transport", "credential_invalid",
                                     "credential_unavailable"])
def test_worker_local_attempt_keeps_masking_and_audits_reason(monkeypatch, failure):
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "invalid key" if failure == "credential_invalid" else "test-only")
    if failure == "credential_unavailable":
        monkeypatch.delenv("OPENAI_API_KEY")

        def missing_secret(path):
            raise FileNotFoundError()

        monkeypatch.setattr("app.libs.ai.model_client.Path.read_text", missing_secret)
    client = httpx.Client
    calls, events = [], []
    reason = f"http_{failure}" if isinstance(failure, int) else failure

    def respond(request):
        assert b"test-secret-marker" not in request.content
        calls.append(request.url.path)
        if request.url.path.endswith("/responses"):
            if failure == "timeout":
                raise httpx.ReadTimeout("private detail")
            if failure == "transport":
                raise httpx.ConnectError("private detail")
            return httpx.Response(failure, text="private detail")
        assert request.url.path == "/api/chat" and "authorization" not in request.headers
        return httpx.Response(200, json={"message": {"content": '{"findings":[]}'}})

    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(respond), **kw))
    model = OllamaClient(policy_extraction=True, audit=events.append)
    model.generate(Selections, instructions="test", payload={"text": "test-secret-marker"},
                   identifiers=("test-secret-marker",))
    assert len(calls) == (1 if reason.startswith("credential") else 2)
    assert model.local_fallbacks == 1 and calls[-1] == "/api/chat"
    assert events[-1]["provider"] == "ollama" and events[-1]["status"] == "complete"
    assert _metadata(events[-1])["fallback_reason"] == reason
    assert "private detail" not in str(events)
    assert "fallback_reason" not in _metadata({"fallback_reason": "private detail"})


def test_double_failure_stops_without_replaying_remote(routes, monkeypatch):
    def unavailable(*args, **kwargs):
        routes.append("responses")
        raise openai_client.OpenAIUnavailable(reason="http_503")

    def failed_local(self, route, *args, **kwargs):
        routes.append(route)
        raise AnalysisUnavailable("Ollama offline")

    monkeypatch.setattr(openai_client, "generate", unavailable)
    monkeypatch.setattr(OllamaClient, "_post", failed_local)
    with pytest.raises(AnalysisUnavailable, match="Ollama offline"):
        OllamaClient().generate(Selections, instructions="test", payload={}, case_assessment=True)
    assert routes == ["responses", "/api/chat"]


def test_case_local_fallback_requires_review(routes, monkeypatch):
    def unauthorized(*args, **kwargs):
        raise openai_client.OpenAIUnavailable(reason="http_401")

    monkeypatch.setattr(openai_client, "generate", unauthorized)
    label = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())[0]
    result = analyze_case(
        case={"id": label["case_id"], "plan_id": label["plan_id"], "service_code": label["service_code"]},
        documents=[{"id": "test", "data": (DATASET / label["attachment"]).read_bytes(), "version": 1}],
        search_mode="bm25",
    )
    assert "local_model_fallback" in result["review_flags"]
    assert result["recommendation"] == "manual_review"
