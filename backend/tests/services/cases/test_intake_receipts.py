"""Receipt retries, cross-channel updates and case analysis versions."""

from datetime import timedelta
from hashlib import sha256

import pytest
from sqlalchemy import select

from app.core.errors import WorkflowError
from app.core.time import utc
from app.database.models import Audit, Job, Submission
from app.services.cases.intake import intake_fax, intake_json


def test_expedited_update_shortens_original_deadline_and_only_changes_queue_once(sessions):
    fields = {
        "member_id": "SYN-001", "service_code": "SYN-SVC-001", "service_date": "2026-12-14",
        "diagnosis_codes": ["M54.50"], "provider_npi": "1234567890",
    }
    with sessions.begin() as db:
        def submit(key, channel, urgency):
            return intake_json(
                db, provider_id="provider-a", actor_id="clerk", channel=channel,
                payload={**fields, "submission_id": key, "urgency": urgency},
            )

        original = submit("first", "portal", "standard")
        received = utc(original.received_at)
        assert utc(original.deadline_at) == received + timedelta(hours=168)
        assert submit("update", "fhir", "expedited").id == original.id
        assert submit("update", "fhir", "expedited").id == original.id
        latest = submit("repeat", "portal", "standard")
        assert latest.id == original.id
        assert latest.urgency == "expedited"
        assert utc(latest.deadline_at) == received + timedelta(hours=72)
        assert latest.document_version == 2
        assert db.scalars(select(Job.document_version).order_by(Job.document_version)).all() == [1, 2]
        assert sorted(db.scalars(select(Submission.request_key))) == ["first", "repeat", "update"]
        assert sorted(db.scalars(select(Audit.outcome).where(Audit.action == "submit"))) == [
            "associated", "associated", "received", "retry",
        ]


def test_legacy_fax_retry_uses_original_reference_but_rejects_changed_urgency(sessions):
    fax = dict(provider_id="provider-a", actor_id="clerk", filename="fax.pdf", data=b"%PDF-1.4\nexample")
    with sessions.begin() as db:
        original = intake_fax(db, **fax, external_id="first")
        receipt = db.scalar(select(Submission))
        receipt.request_digest = sha256(f"{receipt.request_key}|first|standard".encode()).hexdigest()
        assert intake_fax(db, **fax, external_id="different").id == original.id
        with pytest.raises(WorkflowError, match="submission_key_reused") as error:
            intake_fax(db, **fax, urgency="expedited")
        assert error.value.status_code == 409
        assert original.document_version == 1
