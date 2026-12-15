"""Service-based routing without a provider estimate."""

import pytest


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
        final = user("second-physician").post(url, json=decision)
    else:
        final = first
    assert final.status_code == 200
    assert final.json()["final_decision"] == "approved"
