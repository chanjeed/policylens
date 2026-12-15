"""Exercise the report → database → admin API path without model calls."""

import csv
import json
from pathlib import Path

from app.cli.import_quality import import_report
from evals.run_quality import DATASET, measure_run


def replay_reports():
    labels = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())
    cases = {label["case_id"]: label for label in labels}
    with (Path(__file__).resolve().parents[1] / "evals/issue-5-20261215.csv").open() as source:
        decisions = {row["case_id"]: row for row in csv.DictReader(source)}

    # Replay only the recommendations. Perfect fixture citations isolate gate
    # and comparison semantics. These are not measurements of a live model.
    def replay(column):
        def analyzer(case, audit, **kwargs):
            label = cases[case["id"]]
            audit({"stage": "generation", "provider": "ollama", "model": "fixture",
                   "status": "complete"})
            criteria = []
            for item in label["expected_criteria"]:
                citation = item.get("citation")
                criteria.append({
                    "criterion_id": item["criterion_id"], "result": item["result"],
                    "citation": {**citation, "document_id": citation["path"]} if citation else None,
                })
            return {
                "policy": {"id": label["policy_id"], "version": label["policy_version"]},
                "recommendation": decisions[case["id"]][column],
                "criteria": criteria,
            }

        return measure_run(labels, DATASET, "fts", analyzer)

    return replay("previous"), replay("current")


def test_quality_history_from_packaged_cases(sessions, user):
    previous, current = replay_reports()
    with sessions.begin() as db:
        assert import_report(db, {"runs": [previous]}) == 1
        assert import_report(db, {"runs": [current]}, previous["run_id"]) == 1

    admin = user("systemadmin")
    response = admin.get("/api/operations/quality", params={"run_id": current["run_id"]})
    assert response.status_code == 200
    assert "CASE-SYN-" not in response.text
    data = response.json()
    baseline = next(row for row in data["history"] if row["run_id"] == previous["run_id"])
    assert (baseline["gate"], baseline["false_pends"]) == ("fail", 13)
    assert (data["selected"]["gate"], data["selected"]["false_pends"]) == ("pass", 14)
    assert data["selected"]["approval_recall"]["passed"] == 22
    assert data["comparison"]["status"] == "warning"
    assert {"false_pends", "approval_recall"} <= set(data["comparison"]["warnings"])
    assert data["comparison"]["deltas"]["false_pends"] == 1
