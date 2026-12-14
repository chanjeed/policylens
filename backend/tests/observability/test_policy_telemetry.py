"""Exercise the policy worker with an embedded-text PDF and no network calls."""

from io import BytesIO
import json

import httpx
import pytest
from reportlab.pdfgen.canvas import Canvas

from app.observability import telemetry
from app.database.models import PolicyVersion
from app.services.policies.extraction import extract_policy, process_policy_once


RULE = "The submitted packet must include the signed referral."
METRICS = {
    "done_reason": "stop",
    "prompt_eval_count": 137, "eval_count": 42, "total_duration": 7200000,
    "load_duration": 900000, "prompt_eval_duration": 1100000, "eval_duration": 5000000,
}


@pytest.fixture
def run_worker(sessions, monkeypatch):
    buffer = BytesIO()
    pdf = Canvas(buffer)
    pdf.drawString(50, 700, RULE)
    pdf.drawString(50, 680, "Member ID: SYN-PRIVATE-004")
    pdf.save()
    with sessions.begin() as db:
        row = PolicyVersion(filename="confidential-input.pdf", data=buffer.getvalue(), definition={})
        db.add(row)
        db.flush()
        record_id = row.id

    monkeypatch.setenv("POLICYLENS_CHAT_MODEL", "test-model:7b")

    def run(outcome="success"):
        def respond(client, url, *, json):
            assert url.endswith("/api/chat")
            assert RULE in json["messages"][1]["content"]
            if outcome == "timeout":
                raise httpx.ReadTimeout("private-timeout-detail")
            content = "private-invalid-response" if outcome == "schema" else valid_response
            return httpx.Response(200, request=httpx.Request("POST", url),
                                  json={"message": {"content": content}, **METRICS})

        valid_response = json.dumps({
            "title": "private-output-title",
            "criteria": [{"page": 1, "text": RULE, "required_documents": []}],
        })
        monkeypatch.setattr(httpx.Client, "post", respond)
        assert process_policy_once(sessions)
        with sessions() as db:
            draft = db.get(PolicyVersion, record_id)
            assert draft.status == "draft" and draft.lease_until is None
            assert RULE in draft.pages[0]
            if outcome == "success":
                assert draft.error_code is None
                assert draft.definition["criteria"][0]["text"] == RULE
            return draft

    return run


@pytest.mark.parametrize(("outcome", "error"), [
    ("success", None), ("timeout", "suggestions_timeout"), ("schema", "suggestions_unavailable"),
])
def test_policy_trace(run_worker, exporter, outcome, error):
    draft = run_worker(outcome)
    assert draft.error_code == error
    spans = exporter.get_finished_spans()
    root, = [s for s in spans if s.parent is None]
    assert root.name == "policy.extract"
    assert root.attributes["policy_version_id"] == draft.id
    assert root.attributes["revision"] == draft.revision - 1
    assert root.status.status_code.name == ("ERROR" if error else "OK")
    if error:
        assert root.attributes["error_code"] == error
    for span in spans:
        assert span.context.trace_id == root.context.trace_id
        if span is not root:
            assert span.parent.span_id == root.context.span_id
        assert not span.events
        serialized = span.to_json()
        for private in (RULE, "SYN-PRIVATE-004", "confidential-input.pdf", "private-",
                        "Extract coverage policy metadata"):
            assert private not in serialized

    stages = {s.name: s for s in spans}
    assert stages["policy.pdf"].attributes["page_count"] == 1
    assert stages["policy.select"].attributes["char_count"] >= len(RULE)
    assert "policy.prepare" in stages
    assert stages["policy.save"].attributes["status"] == draft.status
    assert ("policy.verify" in stages) == (outcome == "success")
    if outcome == "success":
        assert stages["policy.verify"].attributes["criterion_count"] == 1
    chats = [s for s in spans if s.name == "ollama.chat"]
    progress = [s.attributes for s in spans if s.name == "policy.progress"]
    assert [p["status"] for p in progress] == (["analyzing", "retrying"] if outcome == "timeout" else ["analyzing"])
    assert all(p["policy_version_id"] == draft.id for p in progress)
    assert [p["attempt"] for p in progress] == [s.attributes["attempt"] for s in chats]
    assert [s.attributes["attempt"] for s in chats] == ([1, 2] if outcome == "timeout" else [1])
    for chat in chats:
        assert chat.attributes["model"] == "test-model:7b"
        assert chat.attributes["timeout_seconds"] == 600
        assert chat.attributes["num_predict"] == 2560
        assert chat.attributes["openinference.span.kind"] == "LLM"
    if outcome == "timeout":
        assert all(s.status.status_code.name == "ERROR" for s in chats)
        assert all("output_tokens_per_second" not in s.attributes for s in chats)
        assert "policy.schema" not in stages
    else:
        assert chats[0].status.status_code.name == "OK"
        assert METRICS.items() <= chats[0].attributes.items()
        assert chats[0].attributes["prompt_tokens_per_second"] == pytest.approx(137 / 0.0011)
        assert chats[0].attributes["output_tokens_per_second"] == 8400
        assert stages["policy.schema"].status.status_code.name == ("ERROR" if error else "OK")


def test_live_progress_precedes_completion(exporter, monkeypatch):
    from threading import Event

    reported = Event()
    original = exporter.export

    def observe(spans):
        result = original(spans)
        if any(s.name == "policy.progress" for s in spans) and len(exporter.get_finished_spans()) >= 2:
            reported.set()
        return result

    monkeypatch.setattr(exporter, "export", observe)
    monkeypatch.setattr(telemetry, "PROGRESS_INTERVAL", 0.01)
    with telemetry.span("policy.extract"):
        with telemetry.policy_progress(1, 600), telemetry.span("ollama.chat"):
            assert reported.wait(2)
            assert all(s.name == "policy.progress" for s in exporter.get_finished_spans())
    spans = exporter.get_finished_spans()
    assert len({s.context.trace_id for s in spans}) == 1
    assert spans[-1].name == "policy.extract"


def test_shared_model_outside_worker_is_not_traced(run_worker, exporter):
    run_worker()
    exporter.clear()
    assert extract_policy([RULE])["criteria"]
    assert not exporter.get_finished_spans()


@pytest.mark.parametrize("endpoint", [None, "http://external.invalid:6006/v1/traces"])
def test_disabled_or_nonlocal_endpoint(run_worker, monkeypatch, endpoint):
    monkeypatch.delenv("POLICYLENS_PHOENIX_ENDPOINT", raising=False)
    if endpoint:
        monkeypatch.setenv("POLICYLENS_PHOENIX_ENDPOINT", endpoint)
    telemetry._tracer.cache_clear()
    try:
        assert telemetry._tracer() is None
        run_worker()
    finally:
        telemetry._tracer.cache_clear()


def test_unavailable_tracer_does_not_interrupt_worker(run_worker, monkeypatch):
    def unavailable():
        raise OSError("tracing unavailable")

    monkeypatch.setattr(telemetry, "_tracer", unavailable)
    run_worker()


def test_export_failure_does_not_interrupt_worker(run_worker, exporter, monkeypatch):
    attempts = []

    def unavailable(spans):
        attempts.extend(s.name for s in spans)
        raise ConnectionError("collector offline")

    monkeypatch.setattr(exporter, "export", unavailable)
    run_worker()
    assert "policy.extract" in attempts
