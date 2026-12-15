"""Provider metadata must stay useful without persisting request or response bodies."""

from sqlalchemy import select

from app.database.models import Audit
from app.observability.telemetry import estimated_cost_nano_usd, span
from app.workers.model_audit import audit_model_call, audit_policy_call


def test_estimate_uses_configured_prices_and_never_guesses_unknown_rates(monkeypatch):
    monkeypatch.delenv("POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION", raising=False)
    monkeypatch.delenv("POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION", raising=False)
    monkeypatch.setenv("POLICYLENS_OPENAI_INPUT_USD_PER_MILLION", "0.4")
    assert estimated_cost_nano_usd(100, 10, 40) is None
    monkeypatch.setenv("POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION", "1.6")
    assert estimated_cost_nano_usd(100, 10, 40) == 56_000
    monkeypatch.setenv("POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION", "0.1")
    assert estimated_cost_nano_usd(100, 10, 40) == 44_000
    assert estimated_cost_nano_usd(100, 10, 101) is None
    assert estimated_cost_nano_usd(-1, 10) is None
    monkeypatch.setenv("POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION", "NaN")
    assert estimated_cost_nano_usd(100, 10, 40) is None


def test_usage_tracing_and_audit_are_allowlisted(monkeypatch, sessions, exporter):
    monkeypatch.setenv("POLICYLENS_OPENAI_MODEL", "example-model")
    usage = dict(model="example-model", prompt_eval_count=100, eval_count=10,
                 cached_input_tokens=40, estimated_cost_nano_usd=44_000)
    event = dict(provider="openai", **usage, input="private", output="private", job_id="private")
    with span("case.analysis"), span("openai.responses", **event):
        audit_model_call(sessions, event, case_id="case", job_id="job")
    request, root = exporter.get_finished_spans()
    assert request.parent.span_id == root.context.span_id
    assert request.attributes["openinference.span.kind"] == "LLM"
    assert usage.items() <= request.attributes.items()
    assert "private" not in request.to_json()
    with sessions() as db:
        entry = db.scalars(select(Audit)).one()
        assert entry.case_id == "case"
        assert entry.details == dict(provider="openai", **usage, job_id="job")


def test_policy_failure_records_reference_without_untrusted_model(sessions):
    audit_policy_call(sessions, {
        "provider": "ollama", "model": "untrusted-model", "status": "unavailable",
        "estimated_cost_nano_usd": -1, "response": "private", "revision": 9,
    }, policy_version_id="policy", revision=1)
    with sessions() as db:
        entry = db.scalars(select(Audit)).one()
        assert entry.case_id is None and entry.outcome == "failed"
        assert entry.details == {
            "provider": "ollama", "policy_version_id": "policy", "revision": 1,
            "masked_prompt": "policy criteria extraction with source text omitted",
        }
