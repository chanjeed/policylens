"""System admin dashboard isolation, timing and failure semantics."""

from datetime import timedelta

import httpx
from fastapi.testclient import TestClient

from app.database.models import Analysis, Audit, Case, Job, now
from app.main import app
from app.services import operations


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
