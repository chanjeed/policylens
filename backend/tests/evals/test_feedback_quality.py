"""Feedback regression uses approved synthetic inputs and never changes Core."""

import json
import sys

import pytest

from evals.compare_quality import compare_runs, summarize
from evals.run_quality import DATASET, complete_cohort, main, measure_run, passes_gate


def _first_fixture():
    return json.loads((DATASET / "evaluation/feedback_cases.json").read_text())[0]


def _local(*, audit, **kwargs):
    audit({"stage": "generation", "provider": "ollama", "model": "fixture", "status": "complete"})
    return {"recommendation": "manual_review"}


@pytest.mark.parametrize("extra", [
    ["--enforce"], ["--edge"], ["--case-limit", "1"], ["--dataset", "/tmp/alternate"],
])
def test_feedback_cli_rejects_invalid_combinations(monkeypatch, extra):
    monkeypatch.setattr(sys, "argv", ["run_quality", "--feedback", *extra])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_feedback_cli_checks_provider_and_current_approvals_before_analyzing(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["run_quality", "--feedback"])
    monkeypatch.setattr("app.services.analysis.pipeline.analyze_case", lambda **kw: pytest.fail("unexpected inference"))
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    with pytest.raises(SystemExit):
        main()
    assert "local generation" in capsys.readouterr().err
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "ollama")
    monkeypatch.setenv("POLICYLENS_DATASET_ROOT", "/tmp/alternate")
    with pytest.raises(SystemExit):
        main()
    assert "bundled dataset" in capsys.readouterr().err
    monkeypatch.delenv("POLICYLENS_DATASET_ROOT")
    monkeypatch.setattr("app.services.feedback_fixtures.approved_labels", lambda db: [])
    with pytest.raises(SystemExit):
        main()
    assert "No approved" in capsys.readouterr().err


def test_approved_feedback_runs_independently_and_compares(monkeypatch, tmp_path):
    label = _first_fixture()
    output = tmp_path / "feedback.json"
    monkeypatch.setattr(sys, "argv", ["run_quality", "--feedback", "--output", str(output)])
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "ollama")
    monkeypatch.setattr("app.services.feedback_fixtures.approved_labels", lambda db: [label])
    monkeypatch.setattr("app.services.analysis.pipeline.analyze_case", _local)
    assert main() == 0
    report = json.loads(output.read_text())
    previous, = summarize(report, approved_labels=[label])
    assert previous["dataset"] == "feedback" and previous["complete"]
    assert previous["gate"] == "not_applicable" and not passes_gate(report["runs"][0])
    assert previous["cases"] == previous["false_pends"] == 1
    assert label["case_id"] not in json.dumps(previous)

    def corrected(**kwargs):
        _local(**kwargs)
        return {
            "policy": {"id": label["policy_id"], "version": label["policy_version"]},
            "recommendation": "approve",
            "criteria": [
                {**item, "citation": dict(item["citation"], document_id=label["attachment"])}
                for item in label["expected_criteria"]
            ],
        }

    candidate = measure_run([label], DATASET, "bm25", corrected, dataset_name="feedback")
    current, = summarize({"runs": [candidate]}, approved_labels=[label])
    assert current["gold_citation_agreement"]["rate"] == 1
    assert compare_runs(previous, current)["deltas"]["false_pends"] == -1
    core = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())
    assert len(core) == 200 and complete_cohort(core, "core")
    assert not complete_cohort(core + [label], "core")


def test_feedback_import_revalidates_cohort_and_versions():
    label = _first_fixture()
    run = measure_run([label], DATASET, "bm25", _local, dataset_name="feedback")
    for approved in (None, [], [dict(label, expected_recommendation="manual_review")]):
        with pytest.raises(ValueError):
            summarize({"runs": [run]}, approved_labels=approved)
    trace, = run["decision_traces"]
    for patch in (
        {"dataset_version": "0" * 64},
        {"decision_traces": [dict(trace, case_id="CASE-FB-999")]},
        {"generation": dict(run["generation"], fallback_cases=1)},
    ):
        with pytest.raises(ValueError):
            summarize({"runs": [{**run, **patch}]}, approved_labels=[label])


def test_feedback_runtime_errors_remain_visible():
    label = _first_fixture()

    def failed(**kwargs):
        raise RuntimeError("sensitive details")

    run = measure_run([label], DATASET, "bm25", failed, dataset_name="feedback")
    summary, = summarize({"runs": [run]}, approved_labels=[label])
    assert summary["error_count"] == 1 and summary["cases_evaluated"] == 0
    assert summary["gate"] == "not_applicable"
    assert "runtime_errors" in compare_runs(summary, summary)["reasons"]
    assert "sensitive" not in json.dumps(summary)
