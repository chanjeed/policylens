"""Extraction must respect the current editor revision and the worker lease."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.database.models import Audit, PolicyVersion, now
from app.privacy import dataset_root
from app.services.policies.extraction import process_policy_once
from app.services.policies.extraction_job import claim_upload


@pytest.mark.parametrize("newer_status", ["extracting", "draft"])
@pytest.mark.parametrize("module", ["app.services.policies.extraction", "app.workflows.policy_extraction"])
def test_expired_worker_cannot_overwrite_new_claim(sessions, monkeypatch, newer_status, module):
    pdf = dataset_root() / "synthetic_policies/pdf/SYN-001_v1_Lumbar_MRI.pdf"
    with sessions.begin() as db:
        row = PolicyVersion(
            filename=pdf.name, data=pdf.read_bytes(), definition={"source": "public"},
            status="extracting", lease_until=now() + timedelta(minutes=5),
        )
        db.add(row)
        db.flush()
        record_id = row.id

    assert not process_policy_once(sessions)
    with sessions.begin() as db:
        db.get(PolicyVersion, record_id).lease_until = now() - timedelta(seconds=1)

    def reclaim_during_extraction(pages, **kwargs):
        with sessions.begin() as db:
            row = db.get(PolicyVersion, record_id)
            assert row.status == "extracting"
            row.lease_until = now() - timedelta(seconds=1)
        replacement = claim_upload(sessions)
        assert replacement.record_id == record_id
        if newer_status == "draft":
            # Simulate the replacement finishing and an editor saving the resulting draft.
            with sessions.begin() as db:
                row = db.get(PolicyVersion, record_id)
                row.status = "draft"
                row.lease_until = None
                row.definition = {"title": "Edited draft"}
        return {"title": "Stale result"}

    monkeypatch.setattr(module + ".extract_policy", reclaim_during_extraction)
    assert process_policy_once(sessions)
    with sessions() as db:
        row = db.get(PolicyVersion, record_id)
        assert row.status == newer_status
        if newer_status == "extracting":
            assert row.lease_until is not None
            assert row.definition == {"source": "public"}
        else:
            assert row.definition == {"title": "Edited draft"}
        assert row.pages == []
        assert db.scalar(select(Audit).where(Audit.action == "policy_extract")) is None
