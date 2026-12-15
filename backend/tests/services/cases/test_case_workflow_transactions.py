"""Check that case changes, queued analysis and audit events share the caller's transaction."""

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.models import Audit, Case, Decision, Job, Submission
from app.workflows import case_decision, case_intake


def test_receipt_conflict_retries_with_only_one_analysis_job(sessions, monkeypatch):
    record_receipt = case_intake.record_receipt
    attempts = []

    def conflict_once(db, case, request, *, is_new):
        assert db.scalars(select(Job.case_id)).all() == [case.id]
        record_receipt(db, case, request, is_new=is_new)
        attempts.append(case.id)
        if len(attempts) == 1:
            raise IntegrityError("receipt conflict", None, ValueError())

    monkeypatch.setattr(case_intake, "record_receipt", conflict_once)
    with sessions.begin() as db:
        case = case_intake.intake_json(db, provider_id="demo", actor_id="clerk", payload={})
        assert len(attempts) == 2
        assert db.scalars(select(Case.id)).all() == [case.id]
        assert db.scalars(select(Submission.case_id)).all() == [case.id]
        assert db.scalars(select(Job.case_id)).all() == [case.id]
        assert db.scalars(select(Audit.outcome)).all() == ["received"]


def test_signature_status_and_audit_roll_back_together(sessions):
    with sessions.begin() as db:
        case = case_intake.intake_json(db, provider_id="demo", actor_id="clerk", payload={})
        case_id, status = case.id, case.status

    with sessions() as db:
        decision = case_decision.decide(
            db, case_id=case_id, reviewer_id="doctor", reviewer_role="physician",
            outcome="approved", reason="Evidence reviewed.", document_version=1,
        )
        event = db.scalars(select(Audit).where(Audit.action == "decision")).one()
        assert decision.id and event.details["decision_id"] == decision.id
        assert event.outcome == db.get(Case, case_id).status
        db.rollback()

    with sessions() as db:
        assert db.get(Case, case_id).status == status
        assert db.scalar(select(Decision)) is None
        assert db.scalar(select(Audit).where(Audit.action == "decision")) is None
