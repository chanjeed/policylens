import json

import pytest

from evals.compare_quality import compare_runs, summarize
from evals.run_quality import DATASET, measure_run, passes_gate


LABELS = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())


def _analyze(*, audit, **kwargs):
    audit({"stage": "generation", "provider": "ollama", "model": "qwen2.5:7b", "status": "complete"})
    return {"recommendation": "manual_review"}


def test_projection_is_aggregate_only_and_hides_incomplete_results():
    run = measure_run(LABELS[:2], DATASET, "bm25", _analyze)
    run["private"] = "sensitive text"
    run["criterion_agreement"]["private"] = "sensitive text"
    summary, = summarize({"runs": [run]})
    assert "sensitive" not in json.dumps(summary)
    assert "CASE-SYN" not in json.dumps(summary)
    assert summary["estimated_cost_nano_usd"] is None
    assert not summary["complete"] and summary["gate"] == "fail"
    assert summary["approval_recall"] == {"passed": 0, "total": 1, "rate": 0}
    assert summary["by_policy"][0]["false_pends"] == 1
    assert summary["by_service"][0]["cases"] == 2
    assert compare_runs(summary, summary)["reasons"] == ["incomplete_cohort"]
    assert measure_run(LABELS[1:2], DATASET, "bm25", _analyze)["approval_recall"]["rate"] is None
    run["generation"]["models"][0]["model"] = "personal information"
    with pytest.raises(ValueError, match="unsupported"):
        summarize({"runs": [run]})


def test_failed_case_and_edge_set_are_distinct():
    def fail(**kwargs):
        raise RuntimeError("sensitive text")

    run = measure_run(LABELS[:1], DATASET, "bm25", fail)
    summary, = summarize({"runs": [run]})
    assert summary["error_count"] == 1 and summary["gate"] == "fail"
    assert "runtime_errors" in compare_runs(summary, summary)["reasons"]
    assert summary["false_pends"] == 0
    assert "sensitive" not in json.dumps(summary)
    edge = json.loads((DATASET / "evaluation/edge_cases.json").read_text())
    run = measure_run(edge[:1], DATASET, "bm25", _analyze, dataset_name="edge")
    summary, = summarize({"runs": [run]})
    assert summary["gate"] == "not_applicable"


def test_cohort_identity_and_safety_are_required_at_gate_boundaries():
    report = {
        "cases": 200, "decision_traces": LABELS, "errors": [],
        "unsupported_approvals": 0, "invalid_recommendations": 0,
        "criterion_agreement": {"rate": .80}, "gold_citation_agreement": {"rate": .95},
        "valid_met_citations": {"rate": 1.0},
    }
    assert passes_gate(report)
    assert not passes_gate(dict(report, decision_traces=LABELS[:-1] + [LABELS[0]]))
    assert not passes_gate(dict(report, decision_traces=LABELS[:-1]))
    assert not passes_gate(dict(report, unsupported_approvals=1))
    assert not passes_gate(dict(report, criterion_agreement={"rate": .79}))


def test_safety_pass_and_regression_warning_can_coexist():
    baseline = {
        "run_id": "previous", "models": ["ollama/v1"], "dataset": "core",
        "dataset_version": "v1", "scoring_version": "1", "pricing_version": "p1",
        "search_mode": "bm25", "search_backend": "portable", "trials": 1, "complete": True, "error_count": 0,
        "false_pends": 13, "approval_recall": {"rate": 23 / 36}, "gate": "fail",
        "case_p95_seconds": 10, "estimated_cost_nano_usd": 100,
    }
    candidate = dict(baseline, run_id="new", models=["ollama/v2"], false_pends=14,
                     approval_recall={"rate": 22 / 36}, gate="pass",
                     case_p95_seconds=12, estimated_cost_nano_usd=115)
    comparison = compare_runs(baseline, candidate)
    assert candidate["gate"] == "pass" and comparison["status"] == "warning"
    assert comparison["warnings"] == ["false_pends", "approval_recall"]
    assert comparison["deltas"]["false_pends"] == 1
    assert comparison["deltas"]["approval_recall"] == pytest.approx(-1 / 36)
    assert comparison["baseline_models"] == ["ollama/v1"]
    costly = dict(baseline, case_p95_seconds=12.1, estimated_cost_nano_usd=116)
    assert compare_runs(baseline, costly)["warnings"] == ["case_p95_seconds", "estimated_cost_nano_usd"]
    unpriced = compare_runs(baseline, dict(costly, pricing_version="p2", case_p95_seconds=None))
    assert unpriced["deltas"]["estimated_cost_nano_usd"] is None
    assert unpriced["status"] == "ok"
    assert compare_runs(dict(baseline, case_p95_seconds=0, estimated_cost_nano_usd=0), costly)["status"] == "ok"
    for key in ("dataset", "dataset_version", "scoring_version", "search_mode", "search_backend", "trials"):
        result = compare_runs(baseline, {**candidate, key: "different"})
        assert result["status"] == "incomparable" and result["reasons"] == [key]
        assert not result["deltas"] and not result["warnings"]


def test_prompt_changes_configuration_only(monkeypatch):
    from app.services.analysis import assessment

    before = measure_run(LABELS[:1], DATASET, "bm25", _analyze)
    monkeypatch.setattr(assessment, "INSTRUCTIONS", assessment.INSTRUCTIONS + "\nTest revision.")
    after = measure_run(LABELS[:1], DATASET, "bm25", _analyze)
    assert before["config_version"] != after["config_version"]
    assert before["dataset_version"] == after["dataset_version"]
    assert before["scoring_version"] == after["scoring_version"]


def test_input_hash_changes_with_labels_and_same_inputs_preserve_version():
    a = measure_run(LABELS[:1], DATASET, "bm25", _analyze)
    b = measure_run(LABELS[:1], DATASET, "bm25", _analyze)
    c = measure_run([dict(LABELS[0], expected_recommendation="manual_review")], DATASET, "bm25", _analyze)
    assert a["run_id"] != b["run_id"]
    assert a["dataset_version"] == b["dataset_version"] != c["dataset_version"]
    for patch in ({"cases": 2}, {"approval_recall": {"passed": 1, "total": 1, "rate": 0}},
                  {"case_p95_seconds": float("nan")}):
        with pytest.raises(ValueError):
            summarize({"runs": [{**a, **patch}]})
