"""Service-based routing without a provider estimate."""

import pytest

from app.database.models import Analysis


def test_approval_reason_matches_current_recommendation(user, sessions):
    receipt = user("provider").post("/api/intakes/json", json={
        "external_id": "reason-test", "member_id": "SYN-MEMBER-007",
        "plan_id": "DEMO-HEALTH", "service_code": "SYN-SVC-001",
    }).json()
    path = f"/api/cases/{receipt['id']}"
    doctor = user("physician")
    assert doctor.get(path).json()["approval_reason_optional"] is False
    with sessions.begin() as db:
        db.add(Analysis(case_id=receipt["id"], document_version=1, result={"recommendation": "approve"}))
    assert doctor.get(path).json()["approval_reason_optional"] is True
    decision = {"outcome": "approved", "document_version": 1}
    for reason in (" 1234567 ", "x" * 3001):
        assert doctor.post(path + "/decisions", json={**decision, "reason": reason}).status_code == 422
    assert doctor.post(path + "/decisions", json={**decision, "outcome": "denied"}).status_code == 422
    assert doctor.post(path + "/decisions", json=decision).status_code == 200


@pytest.mark.parametrize("code, pending", [
    ("SYN-SVC-003", True), ("SYN-SVC-012", True), ("SYN-SVC-001", False),
])
def test_demo_service_review(user, monkeypatch, code, pending):
    monkeypatch.delenv("POLICYLENS_SERVICE_COSTS", raising=False)
    monkeypatch.delenv("POLICYLENS_HIGH_COST_THRESHOLD", raising=False)
    receipt = user("provider").post("/api/intakes/json", json={
        "external_id": "demo-service", "member_id": "SYN-MEMBER-007",
        "plan_id": "DEMO-HEALTH", "service_code": code,
    })
    assert receipt.status_code == 202
    url = f"/api/cases/{receipt.json()['id']}/decisions"
    decision = {"outcome": "approved", "reason": "Reviewed the evidence.", "document_version": 1}
    first = user("physician").post(url, json=decision)
    assert first.status_code == 200
    assert first.json()["second_review_pending"] is pending
    if pending:
        assert first.json()["status"] == "awaiting_second_review"
        assert first.json()["final_decision"] is None
        assert first.json()["already_signed"] is True
        assert first.json()["first_outcome"] == "approved"
        assert user("physician").get("/api/cases?actionable=true").json()["total"] == 0
        assert user("second-physician").get(url.removesuffix("/decisions")).json()["already_signed"] is False
        final = user("second-physician").post(url, json=decision)
    else:
        final = first
    assert final.status_code == 200
    assert final.json()["final_decision"] == "approved"
