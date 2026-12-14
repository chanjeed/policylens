"""Retry only an exhausted job on the current open case."""

import pytest
from sqlalchemy import select

from app.database.models import Analysis, Audit, Case, Job
from app.workers.processor import process_once


@pytest.fixture
def failed(user, sessions):
    res = user("intake").post("/api/intakes/json", json={
        "provider_id": "provider-demo", "service_code": "SYN-SVC-001", "external_id": "retry-demo",
    })
    assert res.status_code == 202
    with sessions.begin() as db:
        case = db.get(Case, res.json()["id"])
        job = db.scalar(select(Job))
        job.status, job.attempts, job.error_code = "failed", 4, "analysis_unavailable"
        case.status = "needs_review"
    return f"/api/cases/{case.id}"


@pytest.mark.parametrize("role", ["intake", "nurse", "physician", "second-physician"])
def test_retry_once(user, sessions, failed, role):
    staff = user(role)
    before = staff.get(failed).json()
    assert before["can_retry_analysis"] and before["analysis_status"] == "failed"
    url = failed + "/analysis/retry"
    assert staff.post(url, json={"document_version": 2}).status_code == 409
    assert staff.post(url, json={"document_version": 1, "force": True}).status_code == 422
    assert staff.post(url, json={"document_version": 1}).status_code == 202
    assert staff.post(url, json={"document_version": 1}).status_code == 409
    queued = staff.get(failed).json()
    assert queued["analysis_status"] == "queued" and not queued["can_retry_analysis"]
    with sessions() as db:
        job = db.scalars(select(Job)).one()
        assert job.attempts == 0 and job.error_code is None
        event = db.scalars(select(Audit).where(Audit.outcome == "requeued")).one()
        assert event.actor_id == role and event.details["document_version"] == 1
    assert process_once(sessions)
    after = staff.get(failed).json()
    assert after["analysis_status"] == "completed" and not after["can_retry_analysis"]
    for key in ("document_version", "received_at", "due_at"):
        assert after[key] == before[key]
    assert staff.post(url, json={"document_version": 1}).status_code == 409


@pytest.mark.parametrize("role", ["provider", "other-provider", "systemadmin"])
def test_no_external_retry(user, failed, role):
    staff = user(role)
    assert "can_retry_analysis" not in staff.get(failed).json()
    assert staff.post(failed + "/analysis/retry", json={"document_version": 1}).status_code in (403, 404)


@pytest.mark.parametrize("state", ["approved", "denied", "pended_info", "awaiting_second_review", "withdrawn"])
def test_locked_case(user, sessions, failed, state):
    with sessions.begin() as db:
        db.scalar(select(Case)).status = state
    staff = user("physician")
    assert not staff.get(failed).json()["can_retry_analysis"]
    assert staff.post(failed + "/analysis/retry", json={"document_version": 1}).status_code == 409


def test_existing_result_blocks_retry(user, sessions, failed):
    with sessions.begin() as db:
        db.add(Analysis(case_id=failed.split("/")[-1], document_version=1, result={}))
    assert user("intake").post(failed + "/analysis/retry", json={"document_version": 1}).status_code == 409
