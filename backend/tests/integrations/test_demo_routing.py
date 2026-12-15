"""Exercise real demo documents through retrieval with both model transports offline."""

import json

import pytest

from app.libs.ai import openai_client
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.services.analysis.assessment import Selections
from app.services.analysis.pipeline import analyze_case
from evals.run_quality import DATASET


@pytest.fixture
def routes(monkeypatch):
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
def test_analysis_checks_pdf_bytes_before_dispatch(routes, altered):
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
    assert [call for call in routes if call != "/api/embed"] == ["/api/chat" if altered else "responses"]


def test_untrusted_and_base_profile_stay_local(routes, monkeypatch):
    client = OllamaClient()
    client.generate(Selections, instructions="test", payload={})
    monkeypatch.delenv("POLICYLENS_GENERATION_PROVIDER")
    client.generate(Selections, instructions="test", payload={}, verified_case=True)
    assert routes == ["/api/chat", "/api/chat"]


def test_policy_masks_before_dispatch(routes):
    OllamaClient(verified_policy_pdf=True).generate(
        Selections, instructions="test", payload={"text": "test-secret-marker"},
        identifiers=("test-secret-marker",),
    )
    assert routes == ["responses"]


def test_only_transient_failures_fall_back(routes, monkeypatch):
    def fail(*args, **kwargs):
        routes.append("responses")
        raise failure

    monkeypatch.setattr(openai_client, "generate", fail)
    client = OllamaClient(verified_policy_pdf=True)
    failure = openai_client.OpenAIUnavailable()
    client.generate(Selections, instructions="test", payload={})
    failure = AnalysisUnavailable()
    with pytest.raises(AnalysisUnavailable):
        client.generate(Selections, instructions="test", payload={})
    assert routes == ["responses", "/api/chat", "responses"]
