"""Internal policy diagnostics must follow the worker's edition and service filters."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.services.analysis.pipeline import analyze_case
from app.database.models import Analysis, Audit, Case, Job, PolicyVersion, now
from app.workers.processor import process_once
from app.services.policies.library import published_policies


def edition(*, status="published", **changes):
    definition = {
        "source": "synthetic", "policy_id": "P", "version": "1", "title": "Test policy",
        "service_type": "Test", "service_codes": ["S"], "plan_id": "PLAN",
        "effective_date": "2026-01-01", "scope": "", "limitations": "", "criteria": [],
    }
    return PolicyVersion(filename="test.pdf", data=b"test", definition=definition | changes, status=status)


@pytest.fixture
def case_id(sessions):
    with sessions.begin() as db:
        case = Case(
            provider_id="provider-demo", plan_id="plan", service_code="s", status="needs_review",
            missing_fields=["applicable_policy"], received_at=datetime(2026, 1, 1, tzinfo=UTC), deadline_at=now(),
        )
        db.add(case)
        db.flush()
        return case.id


@pytest.mark.parametrize(("changes", "editions", "expected"), [
    ({"plan_id": None}, [], "missing_plan"),
    ({"service_code": None}, [], "missing_service"),
    ({}, [{"status": "draft"}, {"status": "retired"}, {"plan_id": "OTHER"}], "no_published_plan"),
    ({}, [{"effective_date": "2026-01-02"}], "no_effective_edition"),
    ({}, [{"effective_date": "2025-01-01"}, {"version": "2", "service_codes": ["OTHER"]}], "no_service_match"),
    ({"policy_id": "OTHER"}, [{}], "policy_id_mismatch"),
    ({}, [{}, {"policy_id": "OTHER"}], "multiple_matches"),
    ({"policy_id": "p"}, [{}, {"policy_id": "OTHER"}], "matched"),
])
def test_diagnostic_for_current_published_catalog(user, sessions, case_id, changes, editions, expected):
    with sessions.begin() as db:
        case = db.get(Case, case_id)
        for key, value in changes.items():
            setattr(case, key, value)
        db.add_all(edition(**fields) for fields in editions)
    detail = user("intake").get(f"/api/cases/{case_id}").json()
    item = detail["policy_diagnostic"]
    assert item["code"] == expected
    assert item["message"] and item["next_step"]
    assert item["received_date"] == "2026-01-01"
    assert item["service_code"] == changes.get("service_code", "s")
    assert item["plan_id"] == ("DEMO-HEALTH" if expected == "missing_plan" else "plan")
    assert detail["missing_fields"] == ["applicable_policy"]
    assert detail["information_request_fields"] == []


def test_case_detail_is_redacted_and_staff_only(user, sessions, case_id):
    with sessions.begin() as db:
        case = db.get(Case, case_id)
        case.plan_id = "SYN-MEMBER-004"
        case.service_code = case.provider_id
        db.add(Analysis(case_id=case_id, document_version=1, result={
            "extracted": {"member_id": {"value": case.plan_id}},
        }))
    path = f"/api/cases/{case_id}"
    for role in ("intake", "nurse", "physician"):
        item = user(role).get(path).json()["policy_diagnostic"]
        assert item["plan_id"] == item["service_code"] == "[redacted]"
        assert "SYN-MEMBER-004" not in str(item) and "provider-demo" not in str(item)
    provider = user("provider").get(path)
    assert provider.status_code == 200 and "policy_diagnostic" not in provider.json()
    assert user("systemadmin").get(path).status_code == 403


def test_analysis_constraints_and_correction_use_only_active_version(user, sessions, case_id):
    with sessions.begin() as db:
        db.add(edition())
        case = db.get(Case, case_id)
        case.service_code = None
        case.policy_id = "P"
        snapshot = {
            "plan_id": case.plan_id, "policy_id": case.policy_id, "policy_version": "2",
            "extracted": {"service_code": {"value": "S", "confidence": 0.99}},
        }
        result = analyze_case(case=snapshot, documents=[], policies=published_policies(db))
        assert result["policy"] is None
        db.add(Analysis(case_id=case_id, document_version=1, result=result))
    path = f"/api/cases/{case_id}"
    staff = user("intake")
    item = staff.get(path).json()["policy_diagnostic"]
    assert item["code"] == "policy_version_mismatch" and item["service_code"] == "S"
    corrected = staff.patch(f"{path}/intake-fields", json={"service_code": "NEW"})
    assert corrected.status_code == 200
    assert "policy_diagnostic" not in corrected.json()
    with sessions() as db:
        assert db.get(Case, case_id).policy_id is None


@pytest.mark.parametrize("original", [None, "OLD"])
def test_intake_plan_correction_reselects_policy(user, sessions, case_id, original):
    with sessions.begin() as db:
        case = db.get(Case, case_id)
        case.plan_id = original
        case.policy_id = "OLD-POLICY"
        db.add(edition())
        db.add(edition(plan_id="OLD", policy_id="OLD-POLICY"))
    path = f"/api/cases/{case_id}"
    endpoint = path + "/intake-fields"
    assert user("nurse").patch(endpoint, json={"plan_id": "PLAN"}).status_code == 403
    staff = user("intake")
    before = staff.get(path).json()
    assert before["fields"].get("plan_id", {}).get("value") == original
    for invalid in ("   ", "X" * 65):
        assert staff.patch(endpoint, json={"plan_id": invalid}).status_code == 422
    for _ in range(2):
        response = staff.patch(endpoint, json={"plan_id": " PLAN "})
        assert response.status_code == 200
        assert response.json()["fields"]["plan_id"]["value"] == "PLAN"
        assert response.json()["document_version"] == 2
        assert response.json()["due_at"] == before["due_at"]
    with sessions() as db:
        assert db.get(Case, case_id).policy_id is None
        assert db.scalars(select(Job).where(Job.case_id == case_id)).one().document_version == 2
        event = db.scalars(select(Audit).where(
            Audit.case_id == case_id, Audit.action == "intake_correction", Audit.outcome == "accepted",
        )).one()
        assert event.details == {"fields": ["plan_id"], "version": 2}
    assert process_once(sessions)
    with sessions() as db:
        result = db.scalars(select(Analysis).where(Analysis.case_id == case_id)).one().result
        assert result["policy"]["id"] == "P"
        assert result["policy"]["plan_id"] == "PLAN"


def test_reanalysis_clears_only_resolved_policy_gap(sessions):
    with sessions.begin() as db:
        db.add(edition())
        snapshot = {"plan_id": "plan", "service_code": "S", "missing_fields": ["member_id", "applicable_policy"]}
        result = analyze_case(case=snapshot, documents=[], policies=published_policies(db))
    assert result["policy"]["id"] == "P"
    assert result["missing_fields"] == ["attachments", "member_id"]
