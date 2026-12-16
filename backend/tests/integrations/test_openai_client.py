"""Contract tests using an in-memory HTTP transport, never live credentials."""

import json

import httpx
import pytest

from app.libs.ai.model_client import AnalysisUnavailable, openai_base_url
from app.libs.ai.openai_client import OpenAIUnavailable, generate
from app.services.analysis.assessment import Selections
from app.services.policies import lcd_candidates
from app.services.policies.extraction import Suggestions, extract_policy


@pytest.fixture
def run(monkeypatch):
    client = httpx.Client

    def invoke(handler, events, schema=Selections, model="gpt-4.1-mini"):
        def mock_client(**kwargs):
            assert kwargs == {"timeout": 17, "follow_redirects": False, "trust_env": False}
            return client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(httpx, "Client", mock_client)
        return generate(
            schema, model=model, api_key="placeholder", instructions="Select sources",
            content="masked evidence", timeout=17, num_predict=450, audit=events.append,
        )

    return invoke


def reply(part, status="completed"):
    return httpx.Response(200, json={
        "status": status,
        "output": [{"type": "message", "role": "assistant", "content": [part]}],
        "usage": {"input_tokens": 15, "input_tokens_details": {"cached_tokens": 5}, "output_tokens": 4},
    })


def test_default_luna_uses_low_effort(run, monkeypatch):
    from app.libs.ai.model_client import openai_model

    monkeypatch.delenv("POLICYLENS_OPENAI_MODEL", raising=False)

    def handler(request):
        body = json.loads(request.content)
        assert body["model"] == "gpt-6-luna"
        assert body["reasoning"] == {"effort": "low"}
        assert body["store"] is False and body["tools"] == []
        return reply({"type": "output_text", "text": '{"findings":[],"clinical_sources":[]}'})

    assert run(handler, [], model=openai_model()) == Selections(findings=[])


@pytest.mark.parametrize("value", ["", "http://gateway.example", "https://", "https://user@gateway.example",
                                   "https://gateway.example?q", "https://gateway.example#fragment"])
def test_invalid_base_url(monkeypatch, value):
    monkeypatch.setenv("POLICYLENS_OPENAI_BASE_URL", value)
    with pytest.raises(AnalysisUnavailable, match="Invalid OpenAI base URL"):
        openai_base_url()


@pytest.mark.parametrize("base", [None, "https://gateway.example/team/v1/"])
def test_structured_response(run, monkeypatch, base):
    if base is None:
        monkeypatch.delenv("POLICYLENS_OPENAI_BASE_URL", raising=False)
    else:
        monkeypatch.setenv("POLICYLENS_OPENAI_BASE_URL", base)
    expected = "https://gateway.example/team/v1" if base else "https://api.openai.com/v1"
    events = []
    monkeypatch.setenv("POLICYLENS_OPENAI_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION", "0.5")
    monkeypatch.setenv("POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION", "2")

    def handler(request):
        assert request.url == expected + "/responses"
        assert request.headers["authorization"] == "Bearer placeholder"
        body = json.loads(request.content)
        assert "reasoning" not in body
        assert body["store"] is False and body["tools"] == []
        assert body["input"] == "masked evidence" and body["max_output_tokens"] == 450
        fmt = body["text"]["format"]
        assert fmt["strict"] and fmt["type"] == "json_schema"
        for obj in [fmt["schema"], *fmt["schema"]["$defs"].values()]:
            assert obj["additionalProperties"] is False
            assert list(obj["properties"]) == obj["required"]
        assert '"default"' not in json.dumps(fmt)
        return reply({"type": "output_text", "text": '{"findings":[],"clinical_sources":[]}'})

    assert run(handler, events) == Selections(findings=[])
    event, = events
    assert event["status"] == "complete" and event["provider"] == "openai"
    assert event["prompt_eval_count"] == 15 and event["eval_count"] == 4
    assert event["cached_input_tokens"] == 5 and event["estimated_cost_nano_usd"] == 20500
    assert "masked evidence" not in str(events) and "placeholder" not in str(events)


@pytest.mark.parametrize("status", [307, 400, 401, 403, 408, 429, 500, 503])
def test_status_classification_and_no_replay(run, status):
    events, attempts = [], []

    def handler(request):
        attempts.append(request.url)
        return httpx.Response(status, text="private error", headers={"Location": "https://example.invalid"})

    with pytest.raises(AnalysisUnavailable) as exc:
        run(handler, events)
    assert isinstance(exc.value, OpenAIUnavailable) == (status in (401, 408, 429, 500, 503))
    if isinstance(exc.value, OpenAIUnavailable):
        assert exc.value.reason == events[0]["fallback_reason"] == f"http_{status}"
    assert len(attempts) == len(events) == 1
    assert "private error" not in str(exc.value) + str(events)
    assert events[0]["status"] == "unavailable"


def test_timeout(run):
    events = []

    def timeout(request):
        raise httpx.ReadTimeout("private error")

    with pytest.raises(OpenAIUnavailable) as exc:
        run(timeout, events)
    assert exc.value.reason == events[0]["fallback_reason"] == "timeout"
    assert "private error" not in str(exc.value) + str(events)
    assert len(events) == 1


@pytest.mark.parametrize("response", [
    reply({"type": "refusal", "refusal": "private error"}),
    reply({"type": "output_text", "text": "private error"}),
    reply({"type": "output_text", "text": '{"findings":[]}'}, "incomplete"),
    httpx.Response(200, json={"output": []}),
    httpx.Response(200, text="private error"),
])
def test_invalid_or_declined_never_falls_back(run, response):
    events = []
    with pytest.raises(AnalysisUnavailable) as exc:
        run(lambda request: response, events)
    assert not isinstance(exc.value, OpenAIUnavailable)
    assert "private error" not in str(exc.value) + str(events)
    assert events[0]["status"] == "unavailable"


def test_policy_schema_normalized_before_submission(run):
    def handler(request):
        schema = json.loads(request.content)["text"]["format"]["schema"]
        assert '"default"' not in json.dumps(schema)
        assert "plan_id" in schema["required"]
        assert "supporting_pages" in schema["$defs"]["ProposedCriterion"]["required"]
        return reply({"type": "output_text", "text": '{"criteria":[]}'})

    with pytest.raises(AnalysisUnavailable):
        run(handler, [], Suggestions)


@pytest.mark.parametrize("model", ["", "a" * 129, "not valid", "sk-placeholder"])
def test_invalid_model_never_dispatched(run, model):
    with pytest.raises(AnalysisUnavailable, match="model configuration"):
        run(lambda request: pytest.fail("unexpected request"), [], model=model)


def test_dynamic_policy_schemas_keep_exact_label_counts(run):
    class Model:
        def generate(self, schema, **kwargs):
            def handler(request):
                spec = json.loads(request.content)["text"]["format"]["schema"]
                assert spec["required"] == list(spec["properties"])
                assert spec["additionalProperties"] is False
                assert '"default"' not in json.dumps(spec)
                labels = spec["properties"]["labels"]
                count = len(next(kwargs["payload"][k] for k in ("excerpts", "evidence_sentences")
                                 if k in kwargs["payload"]))
                assert labels["minItems"] == labels["maxItems"] == count
                values = ["C"] if count == 1 else ["clinical", "context", "document"]
                return reply({"type": "output_text", "text": schema(labels=values).model_dump_json()})

            return run(handler, [], schema)

    pages = ["The note specifies a functional goal.\nThe record shows an old injury.",
             "The packet includes a signed treatment plan."]
    draft = extract_policy(pages, source="synthetic", model=Model())
    assert len(draft["criteria"]) == 2
    group = {1: lcd_candidates.Passage(1, pages[0])}
    assert lcd_candidates.classify([group], Model(), 17) == (["Coverage"], "")
