import json
import sys

import pytest

from evals.run_quality import DATASET, main, measure_run


LABELS = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())[:2]


def test_pipeline_reports_count_override_without_exposing_the_cited_passage(monkeypatch):
    from app.services.analysis import pipeline
    from app.services.analysis.assessment import Finding, Findings
    from app.services.analysis.retrieval import Retrieval
    from app.services.policies.search import Passage

    label = LABELS[1]
    quote = label["expected_criteria"][1]["citation"]["excerpt"]
    passage = Passage("P1", label["attachment"], 1, quote)
    retrieval = Retrieval([[], [passage], []], [[], [], []], "fts")
    findings = Findings(findings=[
        Finding(criterion_id="SYN-001-C2-1", result="met", passage="P1", excerpt=quote),
    ])
    monkeypatch.setattr(pipeline, "retrieve", lambda *args, **kwargs: retrieval)
    monkeypatch.setattr(pipeline, "assess_criteria", lambda *args, **kwargs: findings)
    run = measure_run([label], DATASET, "fts", pipeline.analyze_case)
    decision, = run["decision_traces"]
    short, missing = decision["criteria"][1]["paths"]
    assert short["model_result"] == "met"
    assert short["validated_result"] == "unclear"
    assert short["reason"] == "unsupported_count"
    assert missing["model_result"] is None and missing["reason"] == "missing_finding"
    assert quote not in json.dumps(run)


def test_trace_preserves_alternatives_and_excludes_free_text():
    def analyze(*, case, documents, search_mode, audit, decision_trace):
        for index, model, validated, reason in (
            (1, "met", "unclear", "unsupported_count"),
            (2, "not_met", "not_met", "unchanged"),
        ):
            decision_trace.append({
                "criterion_id": "SYN-001-C2", "path_id": f"SYN-001-C2-{index}",
                "model_result": model, "validated_result": validated, "reason": reason,
                "excerpt": "private clinical text",
            })
        return {
            "policy": {"id": "SYN-001", "version": "1"},
            "recommendation": "manual_review",
            "criteria": [{"criterion_id": "SYN-001-C2", "result": "unclear"}],
            "review_flags": ["clinical_corroboration_required", "private flag"],
            "missing_fields": ["private field"],
        }

    run = measure_run(LABELS[:1], DATASET, "fts", analyze)
    assert "private" not in json.dumps(run)
    decision, = run["decision_traces"]
    assert decision["expected_recommendation"] == "approve"
    assert decision["actual_recommendation"] == "manual_review"
    assert decision["review_flags"] == ["clinical_corroboration_required", "other"]
    assert decision["missing_field_count"] == 1
    criterion = decision["criteria"][1]
    assert criterion["expected_result"] == "met"
    assert criterion["actual_result"] == "unclear"
    assert criterion["paths"] == [
        {"path_id": "SYN-001-C2-1", "model_result": "met", "validated_result": "unclear",
         "reason": "unsupported_count"},
        {"path_id": "SYN-001-C2-2", "model_result": "not_met", "validated_result": "not_met",
         "reason": "unchanged"},
    ]


def test_stream_survives_interruption_and_supports_legacy_analyzers(tmp_path):
    output = tmp_path / "trace.jsonl"

    def analyze(*, audit, case, documents, search_mode):
        if case["id"] == LABELS[0]["case_id"]:
            raise RuntimeError("private exception")
        # First case is already durable while the second is running.
        assert "private" not in output.read_text()
        assert json.loads(output.read_text())["error_type"] == "RuntimeError"
        raise KeyboardInterrupt

    with output.open("x") as stream, pytest.raises(KeyboardInterrupt):
        measure_run(LABELS, DATASET, "fts", analyze, trace_output=stream)
    assert len(output.read_text().splitlines()) == 1


def test_cli_stream_matches_report_and_protects_existing_trace(monkeypatch, tmp_path):
    def analyze(*, decision_trace, **kwargs):
        assert decision_trace == []
        return {"recommendation": "manual_review"}

    monkeypatch.setattr("app.services.analysis.pipeline.analyze_case", analyze)
    output = tmp_path / "trace.jsonl"
    report = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", [
        "run_quality", "--edge", "--case-limit", "1", "--search-mode", "both",
        "--trace-output", str(output), "--output", str(report),
    ])
    assert main() == 0
    traces = [json.loads(line) for line in output.read_text().splitlines()]
    assert [item["search_mode"] for item in traces] == ["fts", "bm25"]
    assert traces == [run["decision_traces"][0] for run in json.loads(report.read_text())["runs"]]
    with pytest.raises(FileExistsError):
        main()
