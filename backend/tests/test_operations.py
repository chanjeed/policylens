"""System admin dashboard isolation, timing and failure semantics."""

from datetime import timedelta
import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
import pytest

from app.database.models import Analysis, Audit, Case, Job, QualityRun, now
from app.main import app
from app.services import operations


def test_quality_history_is_admin_only_and_orders_by_evaluation(user, sessions):
    url = "/api/operations/quality"
    with TestClient(app) as anonymous:
        assert anonymous.get(url).status_code == 401
    assert user("nurse").get(url).status_code == 403
    admin = user("systemadmin")
    assert admin.get(url).json() == {
        "history": [], "selected": None, "comparison": None,
        "feedback": {"total": 0, "matrix": [], "reasons": {}, "candidates": {}},
    }
    assert admin.get(url, params={"run_id": "invalid"}).status_code == 422
    assert admin.get(url, params={"run_id": str(uuid4())}).status_code == 404
    ids = [str(uuid4()) for _ in range(21)]
    with sessions.begin() as db:
        assert db.query(Audit).filter_by(action="operations_access", outcome="denied").count() == 1
        for days, run_id in enumerate(ids):
            db.add(QualityRun(run_id=run_id, evaluated_at=now() - timedelta(days=days),
                              summary={"run_id": run_id}))
    response = admin.get(url)
    assert "no-store" in response.headers["cache-control"]
    assert [row["run_id"] for row in response.json()["history"]] == ids[:20]
    assert response.json()["selected"]["run_id"] == ids[0]
    assert admin.get(url, params={"run_id": ids[-1]}).json()["selected"]["run_id"] == ids[-1]


def test_quality_import_preserves_only_aggregates(user, sessions):
    from app.cli.import_quality import ImportConflict, import_report
    from evals.run_quality import DATASET, measure_run

    def analyze(*, audit, **kwargs):
        audit({"stage": "generation", "provider": "ollama", "model": "qwen2.5:7b", "status": "complete"})
        return {"recommendation": "manual_review"}

    labels = json.loads((DATASET / "evaluation" / "labelled_cases.json").read_text())
    run = measure_run(labels, DATASET, "bm25", analyze)
    run["private_text"] = "do not persist"
    candidate = {**run, "run_id": str(uuid4())}
    with sessions.begin() as db:
        assert import_report(db, {"runs": [run]}) == 1
        assert import_report(db, {"runs": [run]}) == 0
        assert import_report(db, {"runs": [candidate]}, run["run_id"]) == 1
        assert import_report(db, {"runs": [candidate]}, run["run_id"]) == 0
        with pytest.raises(ImportConflict):
            import_report(db, {"runs": [candidate]})
        with pytest.raises(ImportConflict):
            import_report(db, {"runs": [{**run, "case_p95_seconds": 1000}]})
        with pytest.raises(ImportConflict):
            import_report(db, {"runs": [candidate]}, str(uuid4()))
        for row in db.query(QualityRun):
            stored = json.dumps([row.summary, row.comparison])
            for forbidden in ("decision_traces", "CASE-SYN-", "do not persist"):
                assert forbidden not in stored
    result = user("systemadmin").get("/api/operations/quality", params={"run_id": candidate["run_id"]}).json()
    assert result["selected"]["gate"] == "fail"
    assert result["comparison"]["baseline_id"] == run["run_id"]
    assert result["comparison"]["status"] == "ok"


def test_quality_import_incomplete_run_cannot_be_a_baseline(sessions):
    from app.cli.import_quality import ImportConflict, import_report
    from evals.run_quality import DATASET, measure_run

    def fail(**kwargs):
        raise RuntimeError("do not persist")

    labels = json.loads((DATASET / "evaluation" / "labelled_cases.json").read_text())
    failed = measure_run(labels[:1], DATASET, "bm25", fail)
    with sessions.begin() as db:
        assert import_report(db, {"runs": [failed]}) == 1
        with pytest.raises(ImportConflict):
            import_report(db, {"runs": [{**failed, "run_id": str(uuid4())}]}, failed["run_id"])
        assert db.query(QualityRun).one().summary["error_count"] == 1


def test_analysis_cost_uses_complete_jobs_only(user, sessions):
    admin = user("systemadmin")
    url = "/api/operations/usage?days=1"
    assert admin.get(url).json()["per_job"] is None
    with sessions.begin() as db:
        for job, extra in [
            ("a", {}),
            ("a", {"estimated_cost_nano_usd": 10}),
            ("b", {"prompt_eval_count": 272001}),
            ("c", {}),
            ("c", {"cached_input_tokens": None}),
            ("d", {"model": "unknown"}),
        ]:
            db.add(Audit(action="model_call", outcome="recorded", actor_id="worker", actor_role="system",
                         details={"job_id": job, "provider": "openai", "model": "gpt-6-luna",
                                  "prompt_eval_count": 272000, "eval_count": 2, "cached_input_tokens": 1, **extra}))
    data = admin.get(url).json()
    assert (data["priced_jobs"], data["total_jobs"]) == (2, 4)
    assert data["per_job"] == (27_200_920 + 54_401_520) / 2


def test_generation_usage(user, sessions, monkeypatch):
    instant = now()
    monkeypatch.setattr("app.services.ai_usage.now", lambda: instant)
    url = "/api/operations/usage"
    assert user("nurse").get(url).status_code == 403
    admin = user("systemadmin")
    assert admin.get(url + "?days=3").status_code == 422
    with sessions.begin() as db:
        for hours, action, extra in [
            (24, "model_call", {"job_id": "private", "estimated_cost_nano_usd": 7}),
            (1, "model_call", {"job_id": "private", "estimated_cost_nano_usd": 11}),
            (2, "copilot", {"cached_input_tokens": 3}),
            (3, "model_call", {"stage": "embedding"}),
            (25, "workspace_copilot", {}),
        ]:
            db.add(Audit(action=action, outcome="failed" if hours == 24 else "recorded",
                         actor_id="private", actor_role="system", created_at=instant - timedelta(hours=hours),
                         details={"prompt_eval_count": 10, "eval_count": 2, **extra}))
    response = admin.get(url + "?days=1")
    assert "private" not in response.text
    data = response.json()
    assert data["current"] == dict(inputs=30, outputs=6, cached=3, measured=3, records=3, priced=2, cost=18)
    assert data["per_job"] == 18
    assert data["previous"]["priced"] == 0
    assert data["previous"]["inputs"] == 10
    assert len(data["buckets"]) == 24
    assert data["buckets"][0]["cost"] == 7
    for days in (7, 30):
        data = admin.get(url + f"?days={days}").json()
        assert len(data["buckets"]) == days
        assert data["current"]["inputs"] == 40


def test_admin_only_and_outage(user, monkeypatch):
    probes = []

    def timeout(url, **kwargs):
        probes.append(url)
        raise httpx.ReadTimeout("unavailable")

    monkeypatch.setattr(operations.httpx, "get", timeout)
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/operations").status_code == 401
    assert user("nurse").get("/api/operations").status_code == 403
    assert not probes
    response = user("systemadmin").get("/api/operations")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    snapshot = response.json()
    assert len(probes) == 1
    assert snapshot["ollama"] == "unreachable"
    assert snapshot["worker"] == "unknown"
    assert snapshot["success_rate"] is snapshot["avg_analysis_seconds"] is None
    assert snapshot["trend"] == [0] * 24


def test_operations(user, sessions, monkeypatch):
    instant = now()
    monkeypatch.setattr(operations, "now", lambda: instant)
    monkeypatch.setattr(operations.httpx, "get", lambda url, **kw: httpx.Response(
        200, json={"version": "1"}, request=httpx.Request("GET", url),
    ))
    admin = user("systemadmin")
    with sessions.begin() as db:
        for i, status in enumerate(["approved", "needs_review", "received", "received"]):
            db.add(Case(id=f"private-{i}", provider_id="private", status=status,
                        received_at=instant - timedelta(hours=1),
                        deadline_at=instant + timedelta(hours=24 if i == 2 else -1),
                        merged_into="private-1" if i == 3 else None))
        db.flush()
        db.add(Job(case_id="private-1", document_version=1, status="completed",
                   created_at=instant - timedelta(seconds=80)))
        db.add(Analysis(case_id="private-1", document_version=1, result={"private": True},
                        created_at=instant - timedelta(seconds=20)))
        db.add(Job(case_id="private-2", document_version=1, status="queued",
                   available_at=instant - timedelta(minutes=10)))
        for outcome, hours in [("failed", 25), ("completed", 1), ("failed", 2), ("retry_scheduled", 3)]:
            db.add(Audit(action="analysis", outcome=outcome, actor_id="private", actor_role="system",
                         details={"code": "private"}, created_at=instant - timedelta(hours=hours)))
    response = admin.get("/api/operations")
    assert "private" not in response.text
    data = response.json()
    assert data["ollama"] == "online"
    assert data["worker"] == "stalled"
    assert data["jobs"] == {"queued": 1, "running": 0, "failed": 0, "completed": 1}
    assert data["cases_24h"] == 3
    assert data["overdue"] == data["due_24h"] == data["needs_review"] == 1
    assert data["success_rate"] == 50
    assert data["avg_analysis_seconds"] == 60
    assert data["trend"] == [0] * 23 + [1]
    assert [item["outcome"] for item in data["errors"]] == ["failed", "retry_scheduled"]
    for minutes, expected in [(5, "active"), (-1, "stalled")]:
        with sessions.begin() as db:
            job = db.query(Job).filter_by(case_id="private-2").one()
            job.status = "running"
            job.lease_until = instant + timedelta(minutes=minutes)
        assert admin.get("/api/operations").json()["worker"] == expected
