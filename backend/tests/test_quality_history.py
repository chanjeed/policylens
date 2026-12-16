"""Exercise the report → database → admin API path without model calls."""

import csv
import json
from pathlib import Path

from app.cli.import_quality import import_report
from evals.run_quality import DATASET, measure_run


def test_quality_job(user, monkeypatch):
    from app.routers import operations
    from app.services import quality_evaluation as service

    job = service.Evaluation()
    monkeypatch.setattr(operations, "evaluation", job)
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")
    monkeypatch.setenv("POLICYLENS_OPENAI_MODEL", "fixture")
    pending = []
    monkeypatch.setattr(service, "Thread", lambda **kw: type(
        "Deferred", (), {"start": lambda self: pending.append(kw["target"])}
    )())
    url = "/api/operations/quality/job"
    nurse = user("nurse")
    assert nurse.get(url).status_code == 403
    assert nurse.post(url, json={}).status_code == 403
    admin = user("systemadmin")
    assert admin.get(url).json()["external_model"] == "fixture"
    assert admin.post(url, json={}).status_code == 409
    assert admin.post(url, json={"confirmed_paid_model": "old"}).status_code == 409
    body = {"confirmed_paid_model": "fixture"}
    assert admin.post(url, json=body).status_code == 202
    assert admin.post(url, json=body).status_code == 409

    def fail(settings, progress):
        progress(42, 200)
        assert job.snapshot().completed == 42
        raise ValueError("fixture")

    monkeypatch.setattr(service, "evaluate", fail)
    pending.pop()()
    assert admin.get(url).json()["state"] == "failed"
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "ollama")
    def finish(settings, progress):
        progress(200, 200)
        return "saved-id"

    monkeypatch.setattr(service, "evaluate", finish)
    assert admin.post(url, json={}).status_code == 202
    pending.pop()()
    assert admin.get(url).json()["run_id"] == "saved-id"


def test_core_progress_and_failed_gate_saved(sessions, monkeypatch):
    from app.services import quality_evaluation as evaluation
    from app.database.models import QualityRun

    monkeypatch.setattr(evaluation, "SessionLocal", sessions)

    def unavailable(**kwargs):
        raise RuntimeError("synthetic outage")

    monkeypatch.setattr(evaluation, "analyze_case", unavailable)
    progress = []
    def track(count, total):
        progress.append((count, total))
        return True

    run_id = evaluation.evaluate(evaluation.Settings(), track)
    assert progress == [(i, 200) for i in range(201)]
    with sessions() as db:
        summary = db.get(QualityRun, run_id).summary
        assert summary["gate"] == "fail"
        assert summary["error_count"] == 200


def test_stop_during_edge_case(sessions, user, monkeypatch):
    from uuid import uuid4
    from app.routers import operations
    from app.services import quality_evaluation as service

    job = service.Evaluation()
    monkeypatch.setattr(operations, "evaluation", job)
    monkeypatch.setattr(service, "SessionLocal", sessions)
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "ollama")
    pending = []

    class Deferred:
        def __init__(self, target, **kwargs):
            self.target = target

        def start(self):
            pending.append(self.target)

    monkeypatch.setattr(service, "Thread", Deferred)
    admin, nurse = user("systemadmin"), user("nurse")
    url = "/api/operations/quality/job"
    for invalid in [{"dataset": "edge", "case_limit": 51}, {"case_limit": 0}, {"search_mode": "bad"}]:
        assert admin.post(url, json=invalid).status_code == 422
    options = {"dataset": "edge", "search_mode": "bm25", "case_limit": 5}
    job_id = admin.post(url, json=options).json()["job_id"]
    stop = f"{url}/{job_id}/stop"
    assert nurse.post(stop).status_code == 403
    assert admin.post(f"{url}/{uuid4()}/stop").status_code == 409
    calls = []

    def analyze(**kwargs):
        calls.append(kwargs["search_mode"])
        assert admin.post(stop).json()["state"] == "stopping"
        assert admin.post(url, json={}).status_code == 409
        raise RuntimeError("synthetic outage")

    monkeypatch.setattr(service, "analyze_case", analyze)
    pending.pop()()
    assert calls == ["bm25"]
    result = admin.get(url).json()
    assert result["state"] == "stopped" and result["completed"] == 1
    summary = admin.get("/api/operations/quality").json()["selected"]
    assert summary["stopped"] and summary["requested_cases"] == 5
    assert summary["cases"] == 1 and summary["dataset"] == "edge"
    assert summary["run_id"] == result["run_id"]
    assert admin.post(stop).status_code == 409
    new_id = admin.post(url, json=options).json()["job_id"]
    assert admin.post(stop).status_code == 409
    assert admin.post(f"{url}/{new_id}/stop").status_code == 202
    pending.pop()()
    assert job.snapshot().state == "stopped" and job.snapshot().run_id is None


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

        return measure_run(labels, DATASET, "bm25", analyzer)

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
