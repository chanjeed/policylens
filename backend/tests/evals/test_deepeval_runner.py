from unittest.mock import Mock

import pytest

from evals.run_deepeval import evaluate, examples, metrics


def test_isolated_batch_protocol(monkeypatch, tmp_path):
    import json
    import subprocess
    from evals import run_deepeval as runner

    scorer = tmp_path / "python"
    scorer.touch()
    monkeypatch.setattr(runner, "SCORER", scorer)
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "private")
    run = Mock(return_value=subprocess.CompletedProcess([], 0, '{"means":{"faithfulness":1}}'))
    monkeypatch.setattr(subprocess, "run", run)
    rows = [{"input": "synthetic"}]
    assert runner.score_batch(rows, "gpt-4.1-mini")["means"] == {"faithfulness": 1}
    assert run.call_args.args[0] == [str(scorer), "-m", "evals.score_batch"]
    kwargs = run.call_args.kwargs
    assert json.loads(kwargs["input"]) == {"judge": "gpt-4.1-mini", "rows": rows}
    assert "POLICYLENS_DATABASE_URL" not in kwargs["env"]
    assert kwargs["env"]["DEEPEVAL_TELEMETRY_OPT_OUT"] == "YES"
    assert kwargs["check"]
    run.reset_mock()
    run.return_value = subprocess.CompletedProcess([], 0, '{"error":"APITimeoutError"}')
    with pytest.raises(runner.JudgeTimeout):
        runner.score_batch(rows, "gpt-6-luna")
    run.assert_called_once()
    run.side_effect = subprocess.CalledProcessError(1, [])
    with pytest.raises(subprocess.CalledProcessError):
        runner.score_batch(rows, "gpt-4.1-mini")


def test_score_worker_stdout(monkeypatch, capsys):
    import io
    import json
    import sys
    from evals import run_deepeval, score_batch

    def fake_metrics(model):
        assert model == "gpt-4.1-mini"
        print("library notice")
        return {}

    monkeypatch.setattr(sys, "stdin", io.StringIO('{"judge":"gpt-4.1-mini","rows":[]}'))
    monkeypatch.setattr(run_deepeval, "metrics", fake_metrics)
    monkeypatch.setattr(run_deepeval, "evaluate", lambda rows, judges: {"means": judges})
    score_batch.main()
    assert json.loads(capsys.readouterr().out) == {"means": {}}


def test_worker_redacts_provider_failure(monkeypatch, capsys):
    import io
    import json
    import sys
    from evals import run_deepeval, score_batch

    error = RuntimeError("sensitive provider response")
    error.status_code = 400
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"judge":"gpt-6-luna","rows":[]}'))
    monkeypatch.setattr(run_deepeval, "metrics", Mock(side_effect=error))
    score_batch.main()
    assert json.loads(capsys.readouterr().out) == {"error": "RuntimeError HTTP 400"}


def test_timeout_diagnostics_are_redacted(monkeypatch, capsys):
    import io
    import json
    import sys
    import httpx
    from openai import APITimeoutError
    from evals import run_deepeval, score_batch

    monkeypatch.setenv("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
    pytest.importorskip("deepeval")
    from evals.luna_judge import LunaJudge

    error = APITimeoutError(request=httpx.Request("POST", "https://example.invalid"))
    error.__cause__ = httpx.ReadTimeout("private")
    client = Mock()
    client.responses.parse.side_effect = error
    monkeypatch.setattr(LunaJudge, "load_model", lambda self: client)
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"judge":"gpt-6-luna","rows":[]}'))
    def timeout(rows, judges):
        LunaJudge("gpt-6-luna").generate("private", schema=Mock())

    monkeypatch.setattr(run_deepeval, "evaluate", timeout)
    monkeypatch.setattr(run_deepeval, "metrics", lambda model: {})
    score_batch.main()
    result = json.loads(capsys.readouterr().out)
    assert result.pop("elapsed_ms") >= 0
    assert result == {"error": "APITimeoutError", "phase": "ReadTimeout"}
    client.responses.parse.assert_called_once()


def test_luna_responses_through_all_metrics(monkeypatch):
    import json
    from importlib import import_module

    monkeypatch.setenv("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test")
    pytest.importorskip("deepeval")
    from evals.luna_judge import LunaJudge

    client = LunaJudge("gpt-6-luna").model
    assert client.max_retries == 0 and client.timeout == 300
    calls = []

    def send(request, **kwargs):
        body = json.loads(request.content)
        assert request.url.path == "/v1/responses"
        assert body["model"] == "gpt-6-luna" and body["store"] is False
        assert "temperature" not in body and body["reasoning"]["effort"] == "low"
        field, = body["text"]["format"]["schema"]["properties"]
        calls.append(field)
        values = [{"verdict": "yes", "reason": "ok"}] if field == "verdicts" else ["test"]
        if "ContextualRelevancyVerdict" in body["text"]["format"]["schema"].get("$defs", {}):
            values[0]["statement"] = "test"
        text = json.dumps({field: values})
        # Use the HTTP library selected by the installed OpenAI SDK.
        http = import_module(type(request).__module__.split(".")[0])
        return http.Response(200, request=request, json={
            "id": "resp_test", "object": "response", "status": "completed",
            "output": [{"type": "message", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}],
        })

    monkeypatch.setattr(client._client, "send", send)
    monkeypatch.setattr(LunaJudge, "load_model", lambda self: client)
    rows = [dict(name="test", input="test?", retrieval_context=["test"],
                 actual_output="yes", expected_output="yes")]
    judges = metrics("gpt-6-luna")
    assert evaluate(rows, judges)["means"] == dict.fromkeys(judges, 1.0)
    assert calls.count("verdicts") == 5


def test_rank_and_reference_are_independent():
    item = dict(id="test", input="unused", query="lumbar", relevant=[1],
                passages=["lumbar MRI", "gold", "a", "b", "c"])
    rows = examples([dict(item, relevant=[]), item, item], 1)
    assert len(rows) == 1
    assert rows[0]["retrieval_context"] == ["lumbar MRI", "gold", "a", "b"]
    assert rows[0]["expected_output"] == "gold"


@pytest.mark.parametrize("judge", ["gpt-4.1-mini", "gpt-6-luna"])
def test_five_metrics_offline(monkeypatch, judge):
    monkeypatch.setenv("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test")
    pytest.importorskip("deepeval")
    judges = metrics(judge)
    assert set(judges) == {"faithfulness", "contextual_precision",
                           "contextual_recall", "contextual_relevancy", "answer_relevancy"}
    for metric in judges.values():
        monkeypatch.setattr(metric, "measure", Mock(side_effect=[0.25, 0.75]))
    rows = [dict(name=str(i), input="Question?", retrieval_context=["first", "second"],
                 expected_output="reference") for i in range(2)]
    result = evaluate(rows, judges, lambda q, passages: "generated")
    assert result["means"] == dict.fromkeys(judges, 0.5)
    for metric in judges.values():
        case = metric.measure.call_args.args[0]
        assert case.actual_output == "generated"
        assert case.retrieval_context == ["first", "second"]
        assert case.expected_output == "reference"
    with pytest.raises(ValueError, match="Empty answer"):
        evaluate(rows, judges, lambda q, passages: "")


def test_review_pin_blocks_before_inference(monkeypatch):
    from evals import medcpt_review as review

    monkeypatch.setattr(review.release, "verify", Mock(side_effect=SystemExit("pin")))
    with pytest.raises(SystemExit, match="pin"):
        review.run_review(1, "test", True, Mock())


def test_core_assessment_to_judge(monkeypatch, tmp_path):
    import json
    import os
    from evals import medcpt_review as review

    monkeypatch.setattr(review.os, "environ", dict(os.environ))
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test")
    monkeypatch.delenv("POLICYLENS_DATABASE_URL", raising=False)
    monkeypatch.setattr(review.release, "verify", Mock())
    monkeypatch.setattr(review.embedding, "profile_name", lambda: "medcpt")
    monkeypatch.setattr(review.embedding, "root", lambda: tmp_path)
    (tmp_path / "medcpt-cross").mkdir()
    (tmp_path / "medcpt-cross/revision").write_text("a" * 40)
    encoder = Mock()
    encoder.encode.side_effect = lambda texts, query: [[1., 0.] for _ in texts]
    monkeypatch.setattr(review.embedding, "get_encoder", lambda model: encoder)
    monkeypatch.setattr(review.embedding, "rerank", lambda q, pages, order: order[::-1])

    def generate(schema, *, content, audit, **kwargs):
        audit(dict(stage="generation", status="complete"))
        return schema(findings=[dict(criterion_id=c["criterion_id"], result="unclear", source="NONE")
                                for c in json.loads(content)["criteria"]])

    monkeypatch.setattr(review.release.openai_client, "generate", generate)
    score = Mock(return_value={"means": {}})
    report = review.run_review(1, "test", True, score)
    rows, judge = score.call_args.args
    assert judge == "test" and report["criteria"] == len(rows) == 3
    assert rows[0]["actual_output"].startswith("unclear")
    assert rows[0]["expected_output"].startswith("met")
    assert rows[0]["retrieval_context"]
    assert "retrieval_context" not in json.dumps(report)

    batches = []
    def score_batch(rows, model):
        assert len(rows) == 3 and model == "gpt-test"
        return {"results": [{"id": "private", "scores": {"faithfulness": 0.75}} for _ in rows]}

    review.run_review(2, "gpt-test", True, score_batch, progress=batches.append)
    assert batches == [[{"faithfulness": 0.75}] * 3] * 2
