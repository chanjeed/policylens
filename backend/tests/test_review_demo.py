"""The manual scenarios must be repeatable without changing unrelated cases."""

from pathlib import Path

import pytest
from sqlalchemy import delete, func, select

from app.cli.policy_seed import initial_policies
from app.database.models import (
    Analysis, Audit, Case, Decision, Document, HistoricalDecision, Job, Patient,
    PolicyVersion, ReviewerNote, now,
)
from app.privacy import dataset_root
from app.services.policies.library import Definition
from app.workflows.case_decision import decide


@pytest.fixture
def demo(sessions, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import review_demo

    path, fields = next(initial_policies(dataset_root()))
    definition = Definition.model_validate(fields).model_dump(mode="json")
    for version, status in (("1", "retired"), ("2", "published")):
        with sessions.begin() as db:
            db.add(PolicyVersion(filename=path.name, data=path.read_bytes(), status=status,
                                 definition={**definition, "version": version, "effective_date": "2020-01-01"}))
    return review_demo


def test_backfill_patient_context_and_preserve_signatures(demo, sessions, user):
    with sessions.begin() as db:
        demo.apply(db, "seed")
        ids = dict(db.execute(select(Case.external_id, Case.id)).all())
        signature = db.scalar(select(Decision.id))
        # Reproduce the original fixture, which had only the member IDs.
        db.execute(delete(HistoricalDecision))
        db.execute(delete(Patient))
    nurse, physician = user("nurse"), user("physician")
    path = f"/api/cases/{ids['MRI-1042']}"
    assert "patient_context" not in nurse.get(path).json()
    with sessions.begin() as db:
        demo.apply(db, "seed")
        demo.apply(db, "seed")
        assert db.scalar(select(Decision.id)) == signature
    for ref, count in (("MRI-1042", 2), ("MRI-1043", 2), ("MRI-1044", 2), ("MRI-1045", 1)):
        for reviewer in (nurse, physician):
            detail = reviewer.get(f"/api/cases/{ids[ref]}").json()
            context = detail["patient_context"]
            assert context["age"] > 0 and context["gender"]
            assert context["total"] == len(context["decisions"]) == count
            assert all(row["decision_date"] < detail["received_at"] for row in context["decisions"])
            assert set(context) == {"age", "gender", "total", "decisions"}
    last = nurse.get(path).json()["patient_context"]["decisions"][0]
    assert last["decision"] == "denied" and "conservative care summary" in last["reason"]
    for account in ("provider", "intake"):
        response = user(account).get(path)
        assert response.status_code == 200 and "patient_context" not in response.json()
    with sessions.begin() as db:
        demo.apply(db, "reset")
        assert db.scalar(select(func.count()).select_from(Patient)) == 4
        assert db.scalar(select(func.count()).select_from(HistoricalDecision)) == 7


def test_patient_conflict_does_not_overwrite_directory(demo, sessions):
    with sessions.begin() as db:
        db.add(Patient(id="review-demo-1042", first_name="Another", last_name="Example",
                       birth_date=now().date(), gender="Unknown"))
    with pytest.raises(ValueError, match="Conflicting"), sessions.begin() as db:
        demo.apply(db, "seed")
    with sessions() as db:
        assert db.get(Patient, "review-demo-1042").first_name == "Another"
        assert db.scalar(select(Case.id)) is None


def test_combined_seed_and_reset(demo, sessions):
    import policy_demo
    from app.services.policies.library import publish

    pdf = (dataset_root() / "synthetic_policies/Training-MRI.pdf").read_bytes()
    with sessions.begin() as db:
        other = Case(provider_id="other", external_id="KEEP", deadline_at=now())
        db.add(other)
        editions = set(db.scalars(select(PolicyVersion.id)))
        demo.apply_all(db, "seed", pdf)
        draft = policy_demo.managed_policy(db)
        publish(db, draft)
        case = db.scalar(select(Case).where(Case.external_id == "MRI-1042"))
        case.assigned_to = "nurse"
    with sessions.begin() as db:
        demo.apply_all(db, "seed", pdf)
        assert db.get(Case, case.id).assigned_to == "nurse"
        assert db.get(PolicyVersion, draft.id).status == "published"
        demo.apply_all(db, "reset", pdf)
    with sessions() as db:
        fresh = policy_demo.managed_policy(db)
        assert fresh.status == "draft" and fresh.id != draft.id
        assert set(db.scalars(select(PolicyVersion.id))) == editions | {fresh.id}
        assert db.get(Case, other.id) and not db.get(Case, case.id)
        assert set(db.scalars(select(Case.external_id))) == set(demo.SCENARIOS) | {"KEEP"}


def test_combined_reset_rolls_back_policy_on_case_failure(demo, sessions):
    import policy_demo

    pdf = (dataset_root() / "synthetic_policies/Training-MRI.pdf").read_bytes()
    with sessions.begin() as db:
        demo.apply_all(db, "reset", pdf)
        draft = policy_demo.managed_policy(db)
        case = db.scalar(select(Case))
        db.add(Job(case_id=case.id, document_version=2, status="running"))
    with pytest.raises(ValueError, match="pending analysis"), sessions.begin() as db:
        demo.apply_all(db, "reset", pdf)
    with sessions() as db:
        assert policy_demo.managed_policy(db).id == draft.id
        assert db.get(Case, case.id)


def test_manual_scenarios_and_scoped_reset(demo, sessions, user):
    with sessions.begin() as db:
        other = Case(provider_id="other", external_id="MRI-10420", deadline_at=now())
        db.add(other)
        demo.apply(db, "seed")
    nurse = user("nurse")
    physician = user("physician")
    ids = {row["external_id"]: row["id"] for row in nurse.get("/api/cases").json()["cases"]}
    assert set(ids) == set(demo.SCENARIOS) | {"MRI-10420"}
    gap = nurse.get(f"/api/cases/{ids['MRI-1042']}").json()
    assert [item["status"] for item in gap["criteria"]] == ["met", "met", "unclear"]
    assert gap["nurse_approval_blocker"]
    assert physician.get(f"/api/cases/{ids['MRI-1044']}").json()["policy_change"]["can_reanalyze"]
    assert nurse.get(f"/api/cases/{ids['MRI-1045']}").json()["nurse_approval_blocker"] is None
    with sessions.begin() as db:
        for ref, actor, role in (("MRI-1043", "second-physician", "physician"), ("MRI-1045", "nurse", "nurse")):
            assert decide(db, case_id=ids[ref], reviewer_id=actor, reviewer_role=role,
                          outcome="approved", document_version=1, reason=None).confirmed
        db.add(ReviewerNote(case_id=ids["MRI-1042"], account="nurse", role="nurse", text="Review again."))
        demo.apply(db, "seed")
        assert db.get(Case, ids["MRI-1045"]).status == "approved"
        demo.apply(db, "reset")
    with sessions() as db:
        assert db.get(Case, other.id)
        assert db.get(Case, ids["MRI-1045"]) is None
        assert db.scalar(select(Case.status).where(Case.external_id == "MRI-1045")) == "ready"
        assert db.scalar(select(Case.status).where(Case.external_id == "MRI-1043")) == "awaiting_second_review"
        for model, count in [(Case, 5), (Document, 4), (Analysis, 4), (Decision, 1), (ReviewerNote, 0), (Job, 0)]:
            assert db.scalar(select(func.count()).select_from(model)) == count
        assert db.scalar(select(Audit.id).where(Audit.case_id == ids["MRI-1045"]))


def test_demo_guard_and_collision(demo, sessions, monkeypatch):
    with sessions.begin() as db:
        db.add(Case(provider_id="provider-demo", external_id="MRI-1042", deadline_at=now()))
    for action in ("seed", "reset"):
        with pytest.raises(ValueError, match="conflicts"), sessions.begin() as db:
            demo.apply(db, action)
    with pytest.raises(ValueError, match="backup"), sessions.begin() as db:
        demo.apply(db, "replace")
    monkeypatch.delenv("POLICYLENS_DEMO_ACCOUNTS")
    with pytest.raises(ValueError, match="demo accounts"), sessions.begin() as db:
        demo.apply(db, "reset")


def test_retired_rules_with_different_ids_need_review(demo, sessions):
    with sessions.begin() as db:
        old = db.scalar(select(PolicyVersion).where(PolicyVersion.status == "retired"))
        old.definition = {**old.definition, "criteria": [{**old.definition["criteria"][0], "id": "C1"}]}
        demo.apply(db, "seed")
        case = db.scalar(select(Case).where(Case.external_id == "MRI-1044"))
        result = db.scalar(select(Analysis.result).where(Analysis.case_id == case.id))
        assert case.status == "needs_review"
        assert result["recommendation"] == "pend_for_review"
        assert result["criteria"][0]["result"] == "unclear"


def test_rollback_and_link_protection(demo, sessions, monkeypatch):
    with sessions.begin() as db:
        demo.apply(db, "seed")
        first = db.scalar(select(Case))
    with monkeypatch.context() as patch:
        patch.setattr(demo, "dataset_root", lambda: Path("missing-fixtures"))
        with pytest.raises(FileNotFoundError), sessions.begin() as db:
            demo.apply(db, "reset")
    with sessions.begin() as db:
        assert db.get(Case, first.id)
        db.add(Case(provider_id="other", merged_into=first.id, deadline_at=now()))
    with pytest.raises(ValueError, match="linked"), sessions.begin() as db:
        demo.apply(db, "reset")


def test_single_edition_and_active_job(demo, sessions):
    with sessions.begin() as db:
        db.scalar(select(PolicyVersion).where(PolicyVersion.status == "retired")).status = "draft"
        demo.apply(db, "seed")
        case = db.scalar(select(Case).where(Case.external_id == "MRI-1044"))
        result = db.scalar(select(Analysis.result).where(Analysis.case_id == case.id))
        assert result["policy"]["version"] == "2"
        db.add(Job(case_id=case.id, document_version=2, status="running"))
    with pytest.raises(ValueError, match="pending analysis"), sessions.begin() as db:
        demo.apply(db, "reset")
