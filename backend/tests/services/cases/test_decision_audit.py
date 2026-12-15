"""The audit event identifies supporting documents without copying clinical text."""

import pytest
from sqlalchemy import select

from app.database.models import Analysis, Audit
from app.services.cases.decisions import decide
from app.services.cases.intake import intake_json


@pytest.mark.parametrize("recommendation,reason", [
    ("approve", None),
    ("manual_review", "Supporting records checked."),
])
def test_signature_records_references_only(sessions, recommendation, reason):
    with sessions.begin() as db:
        case = intake_json(db, provider_id="demo", actor_id="clerk", payload={"case_id": "audit"})
        analysis = Analysis(case_id=case.id, document_version=case.document_version, result={
            "recommendation": recommendation,
            "policy": {"id": "SYN-001", "version": "v1"},
            "criteria": [
                {"criterion_id": "C1", "citation": {
                    "document_id": "doc", "page": 2, "excerpt": "Synthetic clinical note.",
                }},
                {"criterion_id": "C2", "citation": None},
            ],
        })
        db.add(analysis)
        db.flush()
        decision = decide(
            db, case_id=case.id, reviewer_id="doctor", reviewer_role="physician",
            outcome="approved", reason=reason, document_version=case.document_version,
        )
        db.flush()
        event = db.scalars(select(Audit).where(Audit.case_id == case.id, Audit.action == "decision")).one()
        assert (event.actor_id, event.actor_role, event.outcome) == ("doctor", "physician", "approved")
        assert event.details == {
            "decision_id": decision.id, "document_version": case.document_version,
            "reason_recorded": reason is not None, "overrides_recommendation": recommendation != "approve",
            "analysis": analysis.id, "policy_id": "SYN-001", "policy_version": "v1",
            "citations": [{"criterion_id": "C1", "document_id": "doc", "page": 2}],
        }
