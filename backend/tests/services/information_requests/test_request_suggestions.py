from datetime import date

import pytest

from app.services.auth import get_principal
from app.database.models import Case, Document, now
from app.services.policies.search import Criterion, Policy
from app.services.information_requests.suggestions import request_suggestions


@pytest.fixture
def packet(monkeypatch, sessions):
    policy = Policy(
        "P", "1", "Plan", "Test", "Service", ("S",), "library/p", date(2020, 1, 1), "", "",
        (Criterion("C1", "Rule", ("Lab report", " lab  report "), 2, ()),
         Criterion("C2", "Rule", ("Referral",), 3, ()),
         Criterion("C3", "Rule", ("Notes",), 4, ())),
    )
    monkeypatch.setattr("app.services.information_requests.suggestions.published_policies", lambda db: (policy,))
    with sessions.begin() as db:
        case = Case(provider_id="demo", plan_id="Plan", service_code="S", deadline_at=now(),
                    status="needs_review", missing_fields=["attachments"])
        db.add(case)
        db.flush()
        yield db, case


def attach(db, case):
    db.add(Document(case_id=case.id, version=1, filename="packet.pdf", sha256="x", data=b"test"))
    db.flush()
    return {
        "policy": {"id": "P", "version": "1", "path": "library/p"},
        "model_calls": 1, "pages": [{"text": "Private details"}],
        "criteria": [
            {"criterion_id": "C1", "result": "unclear", "required_documents": ["Private details"]},
            {"criterion_id": "C2", "result": "not_met"},
            {"criterion_id": "C3", "result": "met"},
        ],
    }


def test_missing_plan_only_uses_verified_demo_analysis(packet, monkeypatch):
    from dataclasses import replace
    from app.services.policies.match import DEFAULT_PLAN
    from app.services.information_requests.suggestions import published_policies

    db, case = packet
    policy, = published_policies(db)
    monkeypatch.setattr("app.services.information_requests.suggestions.published_policies", lambda db: (replace(policy, plan_id=DEFAULT_PLAN),))
    case.plan_id = None
    result = attach(db, case)
    result["policy"]["plan_id"] = DEFAULT_PLAN
    nurse = get_principal(db, "nurse")
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "0")
    assert not any(i["message"] for i in request_suggestions(db, case, result, nurse))
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    warning, suggestion = request_suggestions(db, case, result, nurse)
    assert warning["kind"] == "internal" and DEFAULT_PLAN in warning["label"]
    assert suggestion["source"] == "analysis" and DEFAULT_PLAN not in suggestion["message"]
    result["policy"]["version"] = "old"
    assert not any(i["message"] for i in request_suggestions(db, case, result, nurse))


def test_absent_packet_role_boundary(packet):
    for role in ("provider", "systemadmin"):
        assert request_suggestions(*packet, {}, get_principal(packet[0], role)) == []
    admin, = request_suggestions(*packet, {}, get_principal(packet[0], "intake"))
    assert admin["kind"] == "administrative" and admin["requires_pdf"]
    assert admin["policy_id"] is None and admin["source"] == "administrative"
    items = request_suggestions(*packet, {}, get_principal(packet[0], "nurse"))
    assert items[0] == admin
    assert all(item["source"] == "policy" for item in items[1:])
    assert [i["label"] for i in items[1:]] == ["Lab report", "Referral", "Notes"]
    assert all(i["requires_pdf"] for i in items)


def test_only_unclear_uncited_uses_verified_policy_labels(packet):
    result = attach(*packet)
    assert not request_suggestions(*packet, result, get_principal(packet[0], "intake"))
    item, = request_suggestions(*packet, result, get_principal(packet[0], "physician"))
    assert item["kind"] == "clinical" and not item["requires_pdf"]
    assert item["source"] == "analysis"
    assert item["policy_id"] == "P" and item["policy_page"] == 2 and item["criterion_id"] == "C1"
    assert "Lab report" in item["message"] and "Private details" not in str(item)
    result["criteria"][0]["citation"] = {"excerpt": "Private details"}
    item, = request_suggestions(*packet, result, get_principal(packet[0], "physician"))
    assert item["kind"] == "internal" and not item["message"]


@pytest.mark.parametrize("changes", [
    {"review_flags": ["unreadable_document"]}, {"pages": []}, {"model_calls": 0},
    {"policy": {"id": "P", "version": "2", "path": "library/other"}},
])
def test_uncertain_packet_is_internal_only(packet, changes):
    result = attach(*packet)
    for analysis in ({}, result | changes):
        item, = request_suggestions(*packet, analysis, get_principal(packet[0], "nurse"))
        assert item["kind"] == "internal" and not item["message"]
    packet[1].status = "pended_info"
    assert not request_suggestions(*packet, result, get_principal(packet[0], "nurse"))
