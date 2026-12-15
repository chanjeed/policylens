"""Only confirmed signatures supply feedback, and only reviewed synthetic material reaches evaluation."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database.models import Analysis, Audit, Case, Decision, FeedbackCandidate
from app.services import feedback_fixtures


SIGN = {"outcome": "approved", "reason": "Checked original documents.", "document_version": 1}
CODED = {**SIGN, "feedback_code": "criterion_assessment"}
SELECT = {"status": "selected", "document_version": 1}
DISMISS = {"status": "dismissed", "document_version": 1}


def intake(user, **fields):
    response = user("intake").post("/api/intakes/json", json={
        "external_id": str(uuid4()), "provider_id": "provider-demo",
        "service_code": "SYN-SVC-001", "plan_id": "DEMO-HEALTH", **fields,
    })
    assert response.status_code == 202
    return "/api/cases/" + response.json()["id"]


def test_optional_code_and_snapshot(user, sessions):
    path = intake(user)
    physician = user("physician")
    assert physician.post(path + "/decisions", json={**SIGN, "feedback_code": "free text"}).status_code == 422
    assert physician.post(path + "/decisions", json=SIGN).status_code == 200
    with sessions.begin() as db:
        signed = db.scalars(select(Decision)).one()
        assert signed.analysis_id is signed.feedback_code is None
        assert signed.signed_recommendation == "no_analysis"
        db.add(Analysis(case_id=signed.case_id, document_version=1, result={"recommendation": "approve"}))
    assert physician.get(path + "/feedback").json() == {"candidate": None, "fixtures": []}
    stats = user("systemadmin").get("/api/operations/quality").json()["feedback"]
    assert stats["matrix"] == [{"recommendation": "no_analysis", "outcome": "approved", "count": 1}]
    assert stats["reasons"] == {"unclassified": 1}


def test_second_signature_only_and_privacy(user, sessions, monkeypatch):
    monkeypatch.setenv("POLICYLENS_HIGH_COST_THRESHOLD", "500")
    path = intake(user, estimated_cost=1000)
    doctor, second, admin = user("physician"), user("second-physician"), user("systemadmin")
    url = "/api/operations/quality"
    assert doctor.post(path + "/decisions", json=CODED).json()["second_review_pending"]
    assert doctor.get(path + "/feedback").json()["candidate"] is None
    assert admin.get(url).json()["feedback"]["total"] == 0
    with sessions.begin() as db:
        analysis = Analysis(case_id=path.split("/")[-1], document_version=1, result={"recommendation": "manual_review"})
        db.add(analysis)
    assert second.post(path + "/decisions", json={**SIGN, "feedback_code": "other"}).status_code == 200
    response = admin.get(url)
    assert response.json()["feedback"] == {
        "total": 1, "reasons": {"other": 1}, "candidates": {"pending": 1},
        "matrix": [{"recommendation": "manual_review", "outcome": "approved", "count": 1}],
    }
    assert SIGN["reason"] not in response.text and analysis.case_id not in response.text
    with sessions() as db:
        outcome = db.scalars(select(Decision).where(Decision.confirmed.is_(True))).one()
        assert outcome.analysis_id == analysis.id
        assert db.scalars(select(FeedbackCandidate)).one().decision_id == outcome.id


def test_review_is_bound_to_case_and_version(user, sessions):
    path, other = intake(user), intake(user)
    doctor = user("physician")
    assert doctor.post(path + "/decisions", json=CODED).status_code == 200
    url = path + "/feedback"
    candidate = doctor.get(url).json()["candidate"]
    key = candidate["decision_id"]
    assert candidate == {"decision_id": key, "status": "pending", "synthetic_id": None,
                         "feedback_code": "criterion_assessment"}
    for account in ("nurse", "systemadmin", "provider", "intake"):
        client = user(account)
        assert client.get(url).status_code == 403
        assert client.post(url + "/" + key, json=SELECT).status_code == 403
    assert doctor.post(other + "/feedback/" + key, json=SELECT).status_code == 404
    assert doctor.post(url + "/" + key, json={**SELECT, "document_version": 2}).status_code == 409
    assert doctor.post(url + "/" + key, json={**SELECT, "reason": "free text"}).status_code == 422
    assert doctor.post(url + "/" + key, json=DISMISS).json()["candidate"]["status"] == "dismissed"
    assert doctor.post(url + "/" + key, json=SELECT).status_code == 409
    with sessions.begin() as db:
        assert feedback_fixtures.approved_labels(db) == []
        db.get(Case, path.split("/")[-1]).document_version = 2
    assert doctor.get(url).json()["candidate"] is None
    assert doctor.post(url + "/" + key, json={**SELECT, "document_version": 2}).status_code == 404


def test_only_reviewed_digest_can_enter_evaluation(user, sessions, monkeypatch):
    path = intake(user)
    doctor, reviewer = user("physician"), user("second-physician")
    assert doctor.post(path + "/decisions", json=CODED).status_code == 200
    review = reviewer.get(path + "/feedback").json()
    key = review["candidate"]["decision_id"]
    url = path + "/feedback/" + key
    fixture = feedback_fixtures.fixtures()[0]
    accept = {"status": "accepted", "document_version": 1, "synthetic_id": fixture["case_id"],
              "fixture_digest": fixture["digest"]}
    assert reviewer.post(url, json=accept).status_code == 409
    assert reviewer.post(url, json=SELECT).json()["fixtures"][0]["digest"] == fixture["digest"]
    assert reviewer.post(url, json={**accept, "fixture_digest": None}).status_code == 422
    assert reviewer.post(url, json={**accept, "fixture_digest": "0" * 64}).status_code == 409
    with sessions() as db:
        assert feedback_fixtures.approved_labels(db) == []
    assert reviewer.post(url, json=accept).json()["candidate"]["status"] == "accepted"
    assert reviewer.post(url, json=accept).status_code == 200
    assert reviewer.post(url, json=DISMISS).status_code == 409
    with sessions() as db:
        assert db.get(Decision, key).outcome == "approved"
        assert db.get(Decision, key).reason == SIGN["reason"]
        event = db.scalars(select(Audit).where(Audit.action == "feedback_review", Audit.outcome == "accepted")).one()
        assert event.actor_id == "second-physician" and SIGN["reason"] not in str(event.details)
        assert [row["case_id"] for row in feedback_fixtures.approved_labels(db)] == [fixture["case_id"]]
        monkeypatch.setattr(feedback_fixtures, "fixtures", lambda: [{**fixture, "digest": "0" * 64}])
        with pytest.raises(ValueError):
            feedback_fixtures.approved_labels(db)


@pytest.mark.parametrize("fields", [{"service_code": "SYN-SVC-002"}, {"plan_id": "OTHER"}])
def test_no_cross_plan_or_cross_service_acceptance(user, fields):
    doctor = user("physician")
    path = intake(user, **fields)
    assert doctor.post(path + "/decisions", json=CODED).status_code == 200
    key = doctor.get(path + "/feedback").json()["candidate"]["decision_id"]
    url = path + "/feedback/" + key
    fixture = feedback_fixtures.fixtures()[0]
    options = doctor.post(url, json=SELECT).json()["fixtures"]
    assert fixture["case_id"] not in {row["case_id"] for row in options}
    assert doctor.post(url, json={**SELECT, "status": "accepted", "synthetic_id": fixture["case_id"],
                                  "fixture_digest": fixture["digest"]}).status_code == 409
