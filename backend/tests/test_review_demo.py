"""The manual scenarios must be repeatable without changing unrelated cases."""

import json
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select

from app.cli.policy_seed import initial_policies
from app.database.models import (
    Analysis, Audit, Case, Decision, Document, HistoricalDecision, Job, Patient,
    PolicyVersion, ReviewerNote, Submission, now,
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


def test_demo_ai_missing_policy_rolls_back_batch(demo, sessions):
    with sessions.begin() as db:
        demo.apply(db, "seed")
        original = set(db.scalars(select(Case.id)))
    with pytest.raises(ValueError, match="Missing published policy SYN-002"), sessions.begin() as db:
        demo.prepare_demo(db)
    with sessions.begin() as db:
        assert set(db.scalars(select(Case.id))) == original
        assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_demo_preserves_unrelated_case_with_reserved_number(demo, sessions):
    with sessions.begin() as db:
        db.add(Case(provider_id="other", deadline_at=now()))
    with pytest.raises(ValueError, match="PA-0001042 belongs"), sessions.begin() as db:
        demo.prepare_demo(db)
    with sessions.begin() as db:
        assert db.scalars(select(Case.provider_id)).all() == ["other"]


@pytest.fixture
def demo_library(demo, sessions):
    with sessions.begin() as db:
        for path, fields in initial_policies(dataset_root()):
            if fields["policy_id"] == "SYN-001":
                continue
            db.add(PolicyVersion(filename=path.name, data=path.read_bytes(), status="published",
                                 definition=Definition.model_validate(fields).model_dump(mode="json")))
            if fields["policy_id"] == "SYN-011":
                break
        db.flush()
    return demo


def test_submission_cohort(sessions, user, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    from app.core.time import utc
    from app.database.models.cases import CaseNumberCounter
    from submission_demo import seed_submission
    from review_demo import status

    with sessions.begin() as db:
        seed_submission(db)
    with sessions.begin() as db:
        rows = db.scalars(select(Case).order_by(Case.number)).all()
        assert [c.number for c in rows] == [1042, 1043, *range(1046, 1051), *range(1052, 1063)]
        assert len({c.member_id for c in rows}) == 18
        assert db.scalar(select(func.count()).select_from(Patient)) == 18
        assert db.scalar(select(func.count()).select_from(HistoricalDecision)) == 20
        assert db.scalar(select(Analysis.id)) is None
        assert db.scalar(select(Decision.id)) is None
        assert set(db.scalars(select(Submission.case_id))) == {case.id for case in rows}
        assert set(db.scalars(select(Job.case_id).where(Job.status == "queued"))) == {case.id for case in rows}
        assert len(set(db.scalars(select(Document.sha256)))) == 17
        assert rows[0].urgency == "expedited"
        assert rows[1].status == "received"
        status(db)
        assert "'queued': 18" in capsys.readouterr().out
        assert db.get(CaseNumberCounter, 1).last_number == 1062
        assert db.scalar(select(func.count()).select_from(PolicyVersion).where(
            PolicyVersion.status == "published")) == 20
    nurse = user("nurse")
    for case in rows:
        profile = nurse.get(f"/api/cases/{case.id}").json()["patient_context"]
        assert profile["age"] >= 18 and profile["gender"] and profile["total"] >= 1
        assert utc(case.deadline_at) > now()
    with pytest.raises(ValueError, match="Existing data"), sessions.begin() as db:
        seed_submission(db)


def test_submission_preserves_existing_library(demo, sessions):
    from submission_demo import seed_submission

    with pytest.raises(ValueError, match="empty policy library"), sessions.begin() as db:
        seed_submission(db)
    with sessions.begin() as db:
        assert db.scalar(select(func.count()).select_from(PolicyVersion)) == 2
        assert db.scalar(select(Case.id)) is None


def test_showcase_first_page(demo_library, sessions):
    demo = demo_library
    with sessions.begin() as db:
        assert demo.prepare_demo(db, showcase=True) == 44
        rows = db.scalars(select(Case).order_by(Case.number)).all()
        assert len(rows) == 48
        assert [c.number for c in rows[:10]] == list(range(1042, 1052))
        assert [c.external_id for c in rows[4:10]] == [f"demo-front-{n}" for n in range(1046, 1052)]
        assert not demo.RETIRED.intersection(c.external_id for c in rows)
        ids = [c.id for c in rows[4:]]
        assert not demo.finish_front(db)
    with sessions.begin() as db:
        assert demo.prepare_demo(db, showcase=True) == 0
        assert db.scalars(select(Case.id).order_by(Case.number).offset(4)).all() == ids
        assert db.scalar(select(func.count()).select_from(Job)) == 44


@pytest.fixture
def ai_demo(demo_library, sessions):
    with sessions.begin() as db:
        assert demo_library.prepare_demo(db) == 40
        db.flush()
    return demo_library


def test_demo_mix(demo):
    root = dataset_root() / "synthetic_policies/evaluation"
    labels = {row["case_id"]: row["expected_recommendation"]
              for filename in ("labelled_cases.json", "edge_cases.json")
              for row in json.loads((root / filename).read_text())}
    targets = set(demo.AI_TARGETS.values())
    assert len(targets) == 40
    assert sum(labels[key] == "approve" for key in targets) == 24
    assert len(targets.intersection(demo.LEGACY_TARGETS.values())) == 26


def test_rebalance_legacy_demo(demo_library, sessions, monkeypatch):
    demo = demo_library
    monkeypatch.setattr(demo, "snapshot", lambda *args, **kwargs: "verified")
    with monkeypatch.context() as old, sessions.begin() as db:
        old.setattr(demo, "AI_TARGETS", demo.LEGACY_TARGETS)
        assert demo.prepare_demo(db) == 40
        db.flush()
        for job in db.scalars(select(Job)):
            job.status = "completed"
            db.get(Case, job.case_id).status = "needs_review"
            db.add(Analysis(case_id=job.case_id, document_version=1, result={}))
        before = dict(db.execute(select(Case.external_id, Case.id)).all())
    with pytest.raises(ValueError, match="reviewer activity"), sessions.begin() as db:
        db.add(ReviewerNote(case_id=before["demo-ai-011-C"], account="nurse", role="nurse", text="Review"))
        db.flush()
        demo.rebalance(db, 44, "verified")
    with sessions.begin() as db:
        assert demo.rebalance(db, 44, "verified") == 17
    with sessions.begin() as db:
        assert demo.rebalance(db, 44, "verified") == 0
        after = dict(db.execute(select(Case.external_id, Case.id)).all())
        assert set(after) == demo.AI_TARGETS.keys() | demo.SCENARIOS.keys()
        assert sum(before.get(k) == v for k, v in after.items()) == 30
        assert db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) == 17
        assert set(db.scalars(select(Case.external_id).where(Case.document_version == 2))) == demo.RECHECK
        assert demo.prepare_demo(db) == 0


def test_demo_diagnosis_repair(ai_demo, sessions):
    with sessions.begin() as db:
        cases = db.scalars(select(Case).where(Case.external_id.in_(ai_demo.AI_TARGETS.keys()))).all()
        gaps = {c.external_id for c in cases if "diagnosis_codes" in c.missing_fields}
        assert gaps == {f"demo-ai-{i:03}-F" for i in range(1, 5)}
        expected = {c.id: c.extracted["diagnosis_codes"]["value"] for c in cases if c.external_id not in gaps}
        assert len(expected) == 36
        assert next(c.extracted["diagnosis_codes"]["value"] for c in cases
                    if c.external_id == "demo-ai-004-B") == ["M54.50"]
        for case in cases:
            case.extracted = {k: v for k, v in case.extracted.items() if k != "diagnosis_codes"}
            case.missing_fields = ["diagnosis_codes"]
            case.status = "needs_review"
            db.add(Analysis(case_id=case.id, document_version=1, result={"recommendation": "manual_review"}))
        for job in db.scalars(select(Job)):
            job.status = "completed"
    with sessions.begin() as db:
        assert ai_demo.repair_diagnoses(db) == 36
    with sessions.begin() as db:
        assert db.scalar(select(func.count()).select_from(Audit).where(Audit.action == "intake_correction")) == 36
        assert db.scalar(select(func.count()).select_from(Analysis)) == 44
    with sessions.begin() as db:
        assert ai_demo.repair_diagnoses(db) == 0
        assert ai_demo.prepare_demo(db) == 0
        assert {c.id: c.extracted["diagnosis_codes"]["value"] for c in db.scalars(
            select(Case).where(Case.document_version == 2)
        )} == expected
        assert db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) == 36
        assert db.scalar(select(func.count()).select_from(Analysis)) == 44


def test_demo_ai_only_queues_missing_submissions(ai_demo, sessions, capsys):
    demo = ai_demo
    with sessions.begin() as db:
        scripted = set(db.scalars(select(Case.id).where(Case.external_id.in_(demo.SCENARIOS.keys()))))
        assert len(scripted) == 4
        assert db.scalar(select(func.count()).select_from(Case)) == 44
        assert db.scalar(select(func.count()).select_from(Analysis)) == 4
        assert db.scalar(select(func.count()).select_from(Job)) == 40
        assert len(set(db.scalars(select(Case.policy_id)))) == 11
        jobs = db.scalars(select(Job)).all()
        jobs[0].status = "failed"
        jobs[1].status = "running"
        jobs[-1].status = "completed"
        db.flush()
        demo.remove(db, {jobs[-1].case_id})
    with sessions.begin() as db:
        assert demo.prepare_demo(db) == 1
        db.flush()
        assert scripted.isdisjoint(db.scalars(select(Case.id)))
        ai_ids = set(db.scalars(select(Job.case_id)))
        last = db.scalar(select(demo.CaseNumberCounter.last_number))
        assert demo.prepare_demo(db) == 0
        db.flush()
        assert db.scalar(select(demo.CaseNumberCounter.last_number)) == last
        assert dict(db.execute(select(Case.external_id, Case.number).where(
            Case.external_id.in_(demo.SCENARIOS.keys())
        )).all()) == {f"MRI-{n}": n for n in range(1042, 1046)}
        assert set(db.scalars(select(Job.case_id))) == ai_ids
        assert db.scalar(select(func.count()).select_from(Case)) == 44
        demo.status(db)
        assert "failed" in capsys.readouterr().out
        assert db.scalar(select(func.count()).select_from(Job)) == 40
        assert db.scalar(select(func.count()).select_from(demo.Submission)) == 40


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


def test_combined_seed_and_reset(demo, sessions, monkeypatch, user):
    import policy_demo
    from app.services.policies.library import publish
    from app.libs.ocr import read_pdf

    pdf = (dataset_root() / "synthetic_policies/Training-MRI.pdf").read_bytes()
    monkeypatch.setattr(demo, "snapshot", lambda db, count, *, library: "verified" if library else "")
    with sessions.begin() as db:
        first = db.scalar(select(PolicyVersion).where(PolicyVersion.status == "published"))
        first.pages = [page.text for page in read_pdf(first.data)]
        keep = {first.id}
        for path, fields in initial_policies(dataset_root()):
            if fields["policy_id"] == "SYN-001":
                continue
            data = path.read_bytes()
            pages = [page.text for page in read_pdf(data)]
            row = PolicyVersion(filename=path.name, data=data, pages=pages, status="published",
                                definition=Definition.model_validate(fields).checked(pages))
            db.add(row)
            db.flush()
            if fields["policy_id"] == "SYN-012":
                break
            keep.add(row.id)
        other = Case(provider_id="other", external_id="EXTRA", deadline_at=now())
        db.add(other)
        demo.apply_all(db, "seed", pdf)
        draft = policy_demo.managed_policy(db)
        publish(db, draft)
        case = db.scalar(select(Case).where(Case.external_id == "MRI-1042"))
        case.assigned_to = "nurse"
    with sessions.begin() as db:
        demo.apply_all(db, "seed", pdf)
        assert db.get(Case, case.id).assigned_to == "nurse"
        assert db.get(PolicyVersion, draft.id).status == "published"
        db.add(PolicyVersion(filename="extra.pdf", data=b"test", definition={}, status="draft"))
    with pytest.raises(ValueError, match="extraction"), sessions.begin() as db:
        db.add(PolicyVersion(filename="active.pdf", data=b"test", definition={}, status="extracting"))
        db.flush()
        demo.apply_all(db, "reset", pdf, 5, "verified")
    with pytest.raises(ValueError, match="differs"), sessions.begin() as db:
        db.get(PolicyVersion, first.id).data = b"changed"
        demo.apply_all(db, "reset", pdf, 5, "verified")
    with sessions() as db:
        assert db.get(Case, other.id) and db.get(Case, case.id)
    for count in (5, 4):
        with sessions.begin() as db:
            demo.apply_all(db, "reset", pdf, count, "verified")
        with sessions() as db:
            assert len(keep) == 11
            assert {row.external_id: row.case_number for row in db.scalars(select(Case))} == {
                f"MRI-{n}": f"PA-{n:07d}" for n in range(1042, 1046)
            }
            assert set(db.scalars(select(PolicyVersion.id))) == keep
            assert not db.get(Case, other.id) and not db.get(Case, case.id)
            assert set(db.scalars(select(Case.external_id))) == set(demo.SCENARIOS)
            gap_id = db.scalar(select(Case.id).where(Case.number == 1042))
        _check_demo_preview(user("nurse"), gap_id, sessions, monkeypatch)
    with sessions.begin() as db:
        arrival = Case(provider_id="test", deadline_at=now())
        db.add(arrival)
        db.flush()
        assert arrival.case_number == "PA-0001046"


def _check_demo_preview(nurse, case_id, sessions, monkeypatch):
    from app.libs.ai.model_client import OllamaClient

    def generate(client, schema, *, payload, **kwargs):
        record, = payload["records"]
        assert record["finding"] == "unclear"
        return schema(opening="To help us review", choices=[{"record_number": 1, "wording_number": 1}])

    monkeypatch.setattr(OllamaClient, "generate", generate)
    path = f"/api/cases/{case_id}"
    item, = nurse.get(path).json()["information_request_suggestions"]
    assert (item["source"], item["label"]) == ("demo", "conservative care summary")
    payload = dict(document_version=1, revision=0, suggestion_ids=[item["suggestion_id"]])
    url = path + "/information-requests/compose"
    preview = nurse.post(url, json=payload).json()
    assert preview["source"] == "ai" and item["label"] in preview["message"].casefold()
    from app.services.information_requests.suggestions import _seeded_review
    with sessions() as db:
        result = db.scalar(select(Analysis.result).where(Analysis.case_id == case_id))
        case = db.get(Case, case_id)
        assert "model_calls" not in result
        assert not _seeded_review(db, case, dict(result, model_calls=0))
        with monkeypatch.context() as disabled:
            disabled.setenv("POLICYLENS_DEMO_ACCOUNTS", "0")
            assert not _seeded_review(db, case, result)
        marker = db.scalar(select(Audit).where(Audit.case_id == case_id, Audit.action == "demo_seed"))
        marker.actor_role = "provider"
        db.flush()
        assert not _seeded_review(db, case, result)


def test_incomplete_library_cancels_reset(demo, sessions, monkeypatch):
    monkeypatch.setattr(demo, "snapshot", lambda db, count, **kwargs: "verified")
    with pytest.raises(ValueError, match="Missing published"), sessions.begin() as db:
        row = db.scalar(select(PolicyVersion).where(PolicyVersion.status == "published"))
        row.pages = ["test"] * 10
        demo.apply_all(db, "reset", b"", 0, "verified")


def test_combined_reset_rolls_back_policy_on_case_failure(demo, sessions, monkeypatch):
    import policy_demo

    pdf = (dataset_root() / "synthetic_policies/Training-MRI.pdf").read_bytes()
    with sessions.begin() as db:
        demo.apply_all(db, "seed", pdf)
        draft = policy_demo.managed_policy(db)
        case = db.scalar(select(Case))
        db.add(Job(case_id=case.id, document_version=2, status="running"))
    monkeypatch.setattr(demo, "snapshot", lambda db, count, **kwargs: "verified")
    with pytest.raises(ValueError, match="Data changed"), sessions.begin() as db:
        demo.apply_all(db, "reset", pdf, 4, "stale")
    with pytest.raises(ValueError, match="pending analysis"), sessions.begin() as db:
        demo.apply_all(db, "reset", pdf, 4, "verified")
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
    path = f"/api/cases/{ids['MRI-1043']}"
    pending = user("second-physician").get(path).json()
    assert pending["second_review_pending"] and pending["final_decision"] is None
    first, = [row for row in pending["history"] if row["event"] == "decision"]
    assert first["outcome"] == "awaiting_second_review"
    assert first["first_decision"] == "approved" and first["actor"] == "physician"
    assert "history" not in user("provider").get(path).json()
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
