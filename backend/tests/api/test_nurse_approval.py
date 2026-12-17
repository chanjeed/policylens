"""Nurses can sign only current, clear, low-cost approvals."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from app.database.models import Analysis, Audit, Case, Decision, Document


APPROVE = {"outcome": "approved", "document_version": 1}


@pytest.mark.parametrize("submitted,standard,effective,required", [
    (None, 0, None, False), (None, 1500, 1500, False), (4999, 1500, 4999, False),
    (5000, 1500, 5000, True), (500, 6000, 6000, True),
])
def test_overview_cost_by_role(user, monkeypatch, submitted, standard, effective, required):
    monkeypatch.setenv("POLICYLENS_SERVICE_COSTS", '{"SYN-SVC-001": %d}' % standard)
    monkeypatch.setenv("POLICYLENS_HIGH_COST_THRESHOLD", "5000")
    provider = user("provider")
    receipt = provider.post("/api/intakes/json", json={
        "external_id": "overview-cost", "member_id": "SYN-MEMBER-007",
        "plan_id": "DEMO-HEALTH", "service_code": "SYN-SVC-001", "estimated_cost": submitted,
    })
    assert receipt.status_code == 202
    path = "/api/cases/" + receipt.json()["id"]
    public = provider.get(path).json()
    assert public["estimated_cost"] == submitted and "second_review" not in public
    for role in ("nurse", "physician", "intake"):
        detail = user(role).get(path).json()
        assert detail["estimated_cost"] == effective
        if required:
            assert detail["second_review"] == {"threshold": 5000, "reason": "high_cost"}
        else:
            assert "second_review" not in detail


@pytest.fixture
def ready_case(user, sessions, monkeypatch):
    monkeypatch.setenv("POLICYLENS_SERVICE_COSTS", '{"SYN-SVC-001": 1500}')
    monkeypatch.setenv("POLICYLENS_HIGH_COST_THRESHOLD", "10000")
    receipt = user("provider").post("/api/intakes/json", json={
        "external_id": "clear-approval", "member_id": "SYN-MEMBER-007",
        "plan_id": "DEMO-HEALTH", "service_code": "SYN-SVC-001",
    })
    assert receipt.status_code == 202
    case_id = receipt.json()["id"]
    with sessions.begin() as db:
        case = db.get(Case, case_id)
        case.status, case.missing_fields = "ready", []
        document = Document(case_id=case_id, version=1, filename="note.pdf", data=b"synthetic", sha256="0" * 64)
        db.add(document)
        db.flush()
        source = {"document_id": document.id, "page": 1}
        quote = "Eight weeks of conservative therapy completed."
        db.add(Analysis(case_id=case_id, document_version=1, result={
            "recommendation": "approve", "review_flags": [], "missing_fields": [],
            "policy": {"id": "SYN-001", "version": "1", "source": "synthetic"},
            "pages": [{**source, "text": quote}],
            "criteria": [{"criterion_id": "C1", "result": "met", "citation": {**source, "excerpt": quote}}],
        }))
    return "/api/cases/" + case_id


def test_local_fallback_blocks_even_otherwise_clear_cases(ready_case, user, sessions):
    with sessions.begin() as db:
        analysis = db.scalars(select(Analysis)).one()
        analysis.result = {**analysis.result, "review_flags": ["local_model_fallback"]}
    nurse = user("nurse")
    assert nurse.get(ready_case).json()["local_fallback"] is True
    assert "local_fallback" not in user("provider").get(ready_case).json()
    assert_blocked(nurse, ready_case, sessions)


def test_explicit_nurse_approval_and_audit(ready_case, user, sessions):
    nurse = user("nurse")
    detail = nurse.get(ready_case).json()
    assert detail["nurse_approval_blocker"] is None
    assert detail["final_decision"] is None
    response = nurse.post(ready_case + "/decisions", json=APPROVE)
    assert response.status_code == 200
    assert response.json()["final_decision"] == "approved"
    with sessions() as db:
        signed = db.scalars(select(Decision)).one()
        assert signed.confirmed and signed.reviewer_role == "nurse"
        event = db.scalars(select(Audit).where(Audit.action == "decision")).one()
        assert event.actor_role == "nurse" and event.outcome == "approved"
        assert event.details["decision_id"] == signed.id
        assert event.details["citations"][0]["criterion_id"] == "C1"
    assert nurse.post(ready_case + "/decisions", json=APPROVE).status_code == 409


@pytest.mark.parametrize("extra", [
    {"outcome": "partial"}, {"outcome": "denied"}, {"feedback_code": "criterion_assessment"},
])
def test_clear_case_does_not_grant_other_decisions(ready_case, user, sessions, extra):
    response = user("nurse").post(ready_case + "/decisions", json={
        **APPROVE, **extra, "reason": "Reviewed submitted records.",
    })
    assert response.status_code == 403
    with sessions() as db:
        assert db.scalar(select(Decision)) is None
        assert db.scalar(select(Audit).where(Audit.actor_role == "nurse", Audit.outcome == "denied"))


def assert_blocked(nurse, path, sessions, status=403):
    assert nurse.get(path).json()["nurse_approval_blocker"]
    response = nurse.post(path + "/decisions", json={**APPROVE, "reason": "Override requested."})
    assert response.status_code == status
    with sessions() as db:
        assert db.scalar(select(Decision)) is None
        assert db.scalar(select(Audit).where(Audit.actor_role == "nurse", Audit.outcome == "denied"))


@pytest.mark.parametrize("field, value, status", [
    ("estimated_cost", 10000, 403),
    ("service_code", "UNPRICED", 403),
    ("intake_editor_ids", ["nurse"], 403),
    ("status", "pended_info", 409),
    ("document_version", 2, 409),
])
def test_nurse_eligibility_rechecked_on_submission(ready_case, user, sessions, field, value, status):
    nurse = user("nurse")
    assert nurse.get(ready_case).json()["nurse_approval_blocker"] is None
    with sessions.begin() as db:
        setattr(db.get(Case, ready_case.split("/")[-1]), field, value)
    assert_blocked(nurse, ready_case, sessions, status)


@pytest.mark.parametrize("change", [
    {"recommendation": "manual_review"},
    {"review_flags": ["clinical_corroboration_required"]},
    {"missing_fields": ["diagnosis_codes"]},
    {"criteria": []},
])
def test_nurse_cannot_override_analysis(ready_case, user, sessions, change):
    with sessions.begin() as db:
        analysis = db.scalars(select(Analysis)).one()
        analysis.result = {**analysis.result, **change}
    assert_blocked(user("nurse"), ready_case, sessions)


@pytest.mark.parametrize("change", [
    {"result": "unclear"}, {"result": "not_met"}, {"citation": None},
    {"page": 2}, {"excerpt": "Unrelated statement."}, {"document_id": "other"},
])
def test_nurse_requires_all_criteria_with_grounded_citations(ready_case, user, sessions, change):
    with sessions.begin() as db:
        analysis = db.scalars(select(Analysis)).one()
        criterion = analysis.result["criteria"][0]
        if "result" in change or "citation" in change:
            criterion.update(change)
        else:
            criterion["citation"].update(change)
            if "document_id" in change:
                # A matching page is insufficient if the document is not part of this case.
                analysis.result["pages"][0].update(change)
        flag_modified(analysis, "result")
    assert_blocked(user("nurse"), ready_case, sessions)
