"""Receipt-date edition changes on an already analyzed synthetic case."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.database.models import Analysis, Audit, Case, Document, Job, PolicyVersion
from app.workers.processor import process_once


@pytest.fixture
def changed(user, sessions):
    response = user("intake").post("/api/intakes/json", json={
        "provider_id": "provider-demo", "service_code": "SYN-SVC-009", "plan_id": "DEMO-HEALTH",
    })
    assert response.status_code == 202
    with sessions.begin() as db:
        case = db.get(Case, response.json()["id"])
        case.status = "ready"
        case.missing_fields = []
        db.scalar(select(Job)).status = "completed"
        definition = dict(policy_id="SYN-009", title="Wound Care", plan_id="DEMO-HEALTH",
                          service_codes=["SYN-SVC-009"], service_type="care", source="synthetic",
                          effective_date=case.received_at.date().isoformat(), scope="", limitations="", criteria=[])
        old = PolicyVersion(filename="old.pdf", data=b"", status="retired", definition=dict(definition, version="1"))
        new = PolicyVersion(filename="new.pdf", data=b"", status="published", definition=dict(definition, version="2"))
        db.add_all([old, new])
        db.flush()
        db.add(Analysis(case_id=case.id, document_version=1, result={
            "recommendation": "approve",
            "policy": {"id": "SYN-009", "version": "1", "plan_id": case.plan_id, "path": f"library/{old.id}"},
        }))
    return f"/api/cases/{case.id}", old.id, new.id


def test_first_match_after_publication(user, sessions, changed):
    url, _, new = changed
    reviewer = user("nurse")
    with sessions.begin() as db:
        analysis = db.scalar(select(Analysis))
        db.add(Document(case_id=analysis.case_id, filename="test.pdf", data=b"demo", sha256="a" * 64, version=1))
        analysis.result = {"policy": None, "missing_fields": ["applicable_policy"], "pages": [{"text": "demo"}]}
        db.get(PolicyVersion, new).status = "retired"
    before = reviewer.get(url).json()
    assert "policy_change" not in before
    assert before["information_request_suggestions"][0]["label"].startswith("Verify the applicable policy")
    with sessions.begin() as db:
        db.get(PolicyVersion, new).status = "published"
    after = reviewer.get(url).json()
    assert after["information_request_suggestions"] == []
    change = after["policy_change"]
    assert change["reason"] == "new_match" and change["can_reanalyze"]
    body = {"document_version": 1, "policy_record_id": new}
    action = url + "/analysis/reanalyze"
    with sessions.begin() as db:
        db.get(PolicyVersion, new).status = "retired"
    assert reviewer.post(action, json=body).status_code == 409
    with sessions.begin() as db:
        db.get(PolicyVersion, new).status = "published"
    assert reviewer.post(action, json=body).status_code == 202
    assert reviewer.post(action, json=body).status_code == 409
    assert "policy_change" not in reviewer.get(url).json()


def test_change_visible_only_to_reviewers(user, changed, sessions):
    url, old, new = changed
    detail = user("physician").get(url).json()
    assert detail["applied_policy"]["record_id"] == old
    assert detail["policy_change"]["current"]["record_id"] == new
    assert detail["policy_change"]["previous_status"] == "retired"
    for role in ["intake", "provider"]:
        assert "policy_change" not in user(role).get(url).json()
    with sessions.begin() as db:
        db.get(PolicyVersion, old).status = "published"
        future = db.scalar(select(Case)).received_at.date() + timedelta(days=1)
        row = db.get(PolicyVersion, new)
        row.definition = dict(row.definition, effective_date=future.isoformat())
    assert "policy_change" not in user("nurse").get(url).json()


@pytest.mark.parametrize("role", ["physician", "nurse"])
def test_reanalyze_once_with_receipt_date(user, sessions, changed, role):
    url, old, new = changed
    reviewer = user(role)
    before = reviewer.get(url).json()
    assert before["policy_change"]["can_reanalyze"]
    action = url + "/analysis/reanalyze"
    body = {"document_version": 1, "policy_record_id": new}
    assert reviewer.post(action, json=dict(body, policy_record_id=old)).status_code == 409
    assert reviewer.post(action, json=dict(body, document_version=2)).status_code == 409
    response = reviewer.post(action, json=body)
    assert response.status_code == 202
    assert response.json() == {"analysis_status": "queued", "document_version": 2}
    assert reviewer.post(action, json=body).status_code == 409
    assert reviewer.get(url).json()["ai_recommendation"] is None
    with sessions() as db:
        assert db.scalar(select(Analysis)).result["policy"]["version"] == "1"
        assert db.scalar(select(Audit).where(Audit.outcome == "policy_reanalysis")).actor_id == role
    assert process_once(sessions)
    after = reviewer.get(url).json()
    assert after["analysis_status"] == "completed"
    assert after["applied_policy"]["record_id"] == new
    assert "policy_change" not in after
    for key in ("received_at", "due_at", "documents"):
        assert after[key] == before[key]
    assert reviewer.post(action, json=dict(body, document_version=2)).status_code == 409


@pytest.mark.parametrize("role", ["provider", "intake", "systemadmin"])
def test_no_external_reanalysis(user, changed, role):
    url, _, new = changed
    response = user(role).post(url + "/analysis/reanalyze", json={"document_version": 1, "policy_record_id": new})
    assert response.status_code in (403, 404)


@pytest.mark.parametrize("state", ["approved", "denied", "pended_info", "awaiting_second_review", "withdrawn"])
def test_no_reanalysis_after_signing_or_pending(user, sessions, changed, state):
    url, _, new = changed
    with sessions.begin() as db:
        db.scalar(select(Case)).status = state
    reviewer = user("physician")
    assert not reviewer.get(url).json()["policy_change"]["can_reanalyze"]
    assert reviewer.post(url + "/analysis/reanalyze", json={"document_version": 1, "policy_record_id": new}).status_code == 409


@pytest.mark.parametrize("ambiguous", [True, False])
def test_recheck_catalog(user, sessions, changed, ambiguous):
    url, _, new = changed
    reviewer = user("physician")
    assert reviewer.get(url).json()["policy_change"]["can_reanalyze"]
    with sessions.begin() as db:
        policy = db.get(PolicyVersion, new)
        if ambiguous:
            db.add(PolicyVersion(filename="other.pdf", data=b"", status="published",
                                 definition=dict(policy.definition, policy_id="OTHER")))
        else:
            policy.status = "retired"
    change = reviewer.get(url).json()["policy_change"]
    assert change["current"] is None and not change["can_reanalyze"]
    assert reviewer.post(url + "/analysis/reanalyze", json={"document_version": 1, "policy_record_id": new}).status_code == 409


def test_physician_can_still_sign_without_reanalysis(user, changed):
    url, _, _ = changed
    reviewer = user("physician")
    assert reviewer.get(url).json()["policy_change"]["can_reanalyze"]
    response = reviewer.post(url + "/decisions", json={
        "document_version": 1, "outcome": "approved", "reason": "Synthetic review complete",
    })
    assert response.is_success
    assert not reviewer.get(url).json()["policy_change"]["can_reanalyze"]
