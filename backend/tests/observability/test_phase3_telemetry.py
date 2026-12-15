"""Case worker and standalone embedding traces without network access."""

import httpx
import pytest
from sqlalchemy import select

from app.libs.ai.model_client import InferenceTimeout, OllamaClient
from app.database.models import Job
from app.workers.processor import process_once
from app.services.cases.intake import intake_json


def check_trace(exporter, name, expected_status):
    spans = exporter.get_finished_spans()
    root, = [s for s in spans if s.parent is None]
    assert root.name == name
    assert root.status.status_code.name == expected_status
    for span in spans:
        assert span.context.trace_id == root.context.trace_id
        if span is not root:
            assert span.parent.span_id == root.context.span_id
        assert not span.events
        serialized = span.to_json()
        for marker in ("private-", "0.987654321", "prompt_fingerprint"):
            assert marker not in serialized
    return [s for s in spans if s is not root]


@pytest.mark.parametrize("fails", [False, True])
def test_case_analysis_trace(sessions, exporter, fails, caplog):
    with sessions.begin() as db:
        intake_json(db, provider_id="private-provider", actor_id="private-actor", payload={
            "case_id": "private-request", "member_id": "private-member",
        })

    def analyze(**kwargs):
        if fails:
            raise RuntimeError("private-analysis-error")
        return {"recommendation": "manual_review", "notes": "private-result"}

    assert process_once(sessions, analyzer=analyze)
    assert "private-" not in caplog.text
    if fails:
        assert "Analysis failed" in caplog.text
    with sessions() as db:
        assert db.scalars(select(Job.status)).one() == ("queued" if fails else "completed")
    status = "ERROR" if fails else "OK"
    children = check_trace(exporter, "case.analysis", status)
    run, = [s for s in children if s.name == "case.run"]
    assert run.status.status_code.name == status
    if not fails:
        save, = [s for s in children if s.name == "case.save"]
        assert save.status.status_code.name == "OK"


@pytest.mark.parametrize(("timeouts", "statuses"), [
    (0, ["OK"]), (1, ["ERROR", "OK"]), (2, ["ERROR", "ERROR"]),
])
def test_standalone_embedding_trace(monkeypatch, exporter, timeouts, statuses):
    monkeypatch.setenv("POLICYLENS_EMBED_MODEL", "test-embed:latest")
    vectors = [[0.987654321], [0.5]]
    client = OllamaClient()

    def respond(session, url, *, json):
        assert url.endswith("/api/embed")
        assert len(json["input"]) == 2
        if client.total_calls <= timeouts:
            raise httpx.ReadTimeout("private-timeout")
        return httpx.Response(200, request=httpx.Request("POST", url), json={"embeddings": vectors})

    monkeypatch.setattr(httpx.Client, "post", respond)
    passages = ["private-passage", "private-referral"]
    if timeouts == 2:
        with pytest.raises(InferenceTimeout):
            client.embed(passages)
    else:
        assert client.embed(passages) == vectors

    children = check_trace(exporter, "embedding.batch", statuses[-1])
    attempts = [s for s in children if s.name == "ollama.embed"]
    assert [s.status.status_code.name for s in attempts] == statuses
    for number, attempt in enumerate(attempts, start=1):
        assert attempt.attributes["attempt"] == number
        assert attempt.attributes["input_count"] == 2
        assert attempt.attributes["model"] == "test-embed:latest"
        assert attempt.attributes["openinference.span.kind"] == "EMBEDDING"
