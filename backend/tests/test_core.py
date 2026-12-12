from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.db import Base, build_engine
from app.models import Analysis, Case, Decision, Document, Job, Submission, now
from app.worker import claim_job, finish_job, process_once, requeue_failed_jobs
from app.workflow import WorkflowError, add_document, correct_intake, decide, intake_fax, intake_json, utc


PDF = b"%PDF-1.4\ntest document for persistence"


@pytest.fixture
def sessions():
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()


def test_cross_channel_retries_keep_original_case_and_deadline(sessions):
    with sessions.begin() as db:
        original = intake_json(db, provider_id="plan-a", actor_id="intake-account", payload={
            "case_id": "provider-request-123", "submission_id": "portal-submission-123",
            "member_id": "synthetic-member", "service_code": "SIM-001", "urgency": "expedited",
        })
        original_deadline = utc(original.deadline_at)
        case_id = original.id
        assert original_deadline - utc(original.received_at) == timedelta(hours=72)
    with sessions.begin() as db:
        fax_args = {
            "provider_id": "plan-a", "actor_id": "intake-account", "filename": "fax.pdf",
            "data": PDF, "external_id": "provider-request-123",
        }
        fax = intake_fax(db, **fax_args)
        assert fax.id == case_id
        assert utc(fax.deadline_at) == original_deadline
        assert fax.document_version == 2
        assert intake_fax(db, **fax_args).id == case_id
        assert db.scalar(select(func.count()).select_from(Case)) == 1
        assert db.scalar(select(func.count()).select_from(Submission)) == 2
        assert db.scalar(select(func.count()).select_from(Document)) == 1


def test_rolling_back_intake_does_not_leave_case_or_job(sessions):
    with sessions() as db:
        intake_fax(db, provider_id="plan-a", actor_id="intake-account", filename="fax.pdf", data=PDF)
        db.rollback()
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Case)) == 0
        assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_worker_selects_deadline_priority_and_rejects_expired_lease_writer(sessions):
    with sessions.begin() as db:
        normal = intake_json(db, provider_id="plan-a", actor_id="intake-account", payload={"case_id": "normal"})
        urgent = intake_json(db, provider_id="plan-a", actor_id="intake-account",
                             payload={"case_id": "urgent", "urgency": "expedited"})
    with sessions.begin() as db:
        lease = claim_job(db)
        assert lease is not None
        job_id, first_token = lease
        job = db.get(Job, job_id)
        assert job.case_id == urgent.id
        job.lease_until = now() - timedelta(seconds=1)

    with sessions.begin() as db:
        same_id, second_token = claim_job(db)
        assert same_id == job_id
        assert first_token != second_token
    with sessions.begin() as db:
        finish_job(db, job_id, first_token, {"recommendation": "approve"})
        assert db.scalar(select(Analysis)) is None
        finish_job(db, job_id, second_token, {"recommendation": "manual_review"})
        assert db.scalar(select(Analysis)).result["recommendation"] == "manual_review"
        assert db.scalar(select(Job.status).where(Job.case_id == normal.id)) == "queued"


def test_new_document_supersedes_worker_job_and_analysis_uses_latest_version(sessions):
    with sessions.begin() as db:
        case = intake_json(db, provider_id="plan-a", actor_id="intake-account", payload={"case_id": "versioned"})
        add_document(db, case_id=case.id, actor_id="intake-account", filename="note.pdf", data=PDF)
    seen = []

    def analyzer(*, case, documents, audit):
        seen.append((case["document_version"], documents[0]["version"]))
        return {"recommendation": "manual_review", "missing_fields": ["diagnosis_codes"]}

    assert process_once(session_factory=sessions, analyzer=analyzer)
    assert process_once(session_factory=sessions, analyzer=analyzer)
    assert seen == [(2, 2)]
    with sessions() as db:
        assert dict(db.execute(select(Job.document_version, Job.status)).all()) == {1: "superseded", 2: "completed"}


def test_high_cost_case_needs_distinct_physicians_on_current_version(sessions, monkeypatch):
    monkeypatch.setenv("POLICYLENS_HIGH_COST_THRESHOLD", "500")
    with sessions.begin() as db:
        case = intake_json(db, provider_id="plan-a", actor_id="intake-account", payload={
            "case_id": "high-cost", "estimated_cost": 1_000,
        })
    payload = {
        "case_id": case.id, "reason": "The policy criteria are satisfied.",
        "outcome": "approved", "document_version": 1,
    }
    with sessions.begin() as db:
        with pytest.raises(WorkflowError, match="intake_editor_cannot_sign"):
            decide(db, reviewer_id="intake-account", reviewer_role="physician", **payload)
        first = decide(db, reviewer_id="doctor-one", reviewer_role="physician", **payload)
        assert not first.confirmed

    with sessions.begin() as db:
        assert db.get(Case, case.id).status == "awaiting_second_review"
        with pytest.raises(WorkflowError, match="distinct_second_reviewer_required"):
            decide(db, reviewer_id="doctor-one", reviewer_role="physician", **payload)
        with pytest.raises(WorkflowError, match="physician_required"):
            decide(db, reviewer_id="clinician", reviewer_role="nurse", **payload)
        second = decide(db, reviewer_id="doctor-two", reviewer_role="physician", **payload)
        assert second.confirmed

    with sessions() as db:
        assert db.get(Case, case.id).status == "approved"
        assert db.scalar(select(func.count()).select_from(Decision)) == 2


def test_intake_correction_preserves_receipt_and_queues_new_version(sessions):
    with sessions.begin() as db:
        case = intake_fax(db, provider_id="plan-a", actor_id="intake-account", filename="fax.pdf", data=PDF)
        received_at = utc(case.received_at)
        corrected = correct_intake(
            db, case_id=case.id, actor_id="intake-reviewer",
            corrections={"service_code": "SIM-001", "urgency": "expedited"},
        )
        assert corrected.service_code == "SIM-001"
        assert corrected.document_version == 2
        assert corrected.extracted["service_code"]["source"] == "intake_review"
        assert utc(corrected.deadline_at) - received_at == timedelta(hours=72)
        assert "intake-reviewer" in corrected.intake_editor_ids
        with pytest.raises(WorkflowError, match="expedited_deadline_cannot_be_extended"):
            correct_intake(db, case_id=case.id, actor_id="intake-reviewer", corrections={"urgency": "standard"})


def test_explicit_recovery_requeues_only_current_open_failed_jobs(sessions):
    with sessions.begin() as db:
        case = intake_json(db, provider_id="plan-a", actor_id="intake-account", payload={"case_id": "retry"})
        job = db.scalar(select(Job).where(Job.case_id == case.id))
        job.status = "failed"
        job.attempts = 4

    with sessions.begin() as db:
        assert requeue_failed_jobs(db, ["unrelated-case"]) == 0
        assert requeue_failed_jobs(db, [case.id]) == 1
        job = db.scalar(select(Job).where(Job.case_id == case.id))
        assert job.status == "queued"
        assert job.attempts == 0
