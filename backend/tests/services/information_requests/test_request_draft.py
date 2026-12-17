from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.services.auth import get_principal
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.database.models import Case, Document, now
from app.services.policies.search import load_policies
from app.services.information_requests.draft import compose_draft
from app.services.information_requests.suggestions import request_suggestions
from app.core.errors import WorkflowError


@pytest.fixture
def packet(monkeypatch, sessions):
    policy = next(p for p in load_policies() if p.id == "SYN-001")
    monkeypatch.setattr("app.services.information_requests.suggestions.published_policies", lambda db: (policy,))
    monkeypatch.setattr("app.services.information_requests.draft.published_policies", lambda db: (policy,))
    with sessions() as db:
        case = Case(provider_id="private-provider", member_id="private-member", plan_id=policy.plan_id,
                    service_code=policy.service_codes[0], received_at=datetime(2026, 12, 13, tzinfo=UTC),
                    deadline_at=now(), status="needs_review", missing_fields=["attachments"])
        db.add(case)
        db.commit()
        yield db, case, policy


def test_selected_records_compose_one_request(packet, monkeypatch):
    db, case, policy = packet
    items = request_suggestions(db, case, {}, get_principal(db, "nurse"))
    events = []

    def generate(client, schema, *, payload, **kwargs):
        assert not db.in_transaction()
        assert payload["service"] == "Lumbar MRI"
        note, summary = payload["records"]
        assert note["criteria"] == [rule.text for rule in policy.criteria[:2]]
        assert note["finding"] == "not assessed"
        client.audit({"status": "complete"})
        return schema(opening="To help us review", choices=[
            {"record_number": note["record_number"], "wording_number": 2},
            {"record_number": summary["record_number"], "wording_number": 1},
        ])

    monkeypatch.setattr(OllamaClient, "generate", generate)
    draft = compose_draft(db, case, {}, items, events.append)
    assert events == [{"status": "complete"}]
    assert draft["source"] == "ai"
    text = draft["message"]
    assert text.startswith("To help us review the request for Lumbar MRI")
    assert "as a PDF" in text and "1. The clinician’s note requesting Lumbar MRI." in text
    assert "at least six completed weeks of conservative care" in text
    assert "or a new or progressive motor deficit" in text
    assert "2. A summary of the conservative care provided for this episode." in text
    assert text.count("Thank you") == text.count("page number") == 1


def test_analysis_only_uses_unclear_uncited_criteria_and_no_evidence(packet, monkeypatch):
    db, case, policy = packet
    case.plan_id = None
    db.add(Document(case_id=case.id, version=1, filename="private-file.pdf", sha256="x", data=b"test"))
    db.commit()
    result = {
        "policy": {"id": policy.id, "version": policy.version, "path": policy.path, "plan_id": policy.plan_id},
        "model_calls": 1, "pages": [{"text": "private-evidence"}],
        "criteria": [
            {"criterion_id": "SYN-001-C1", "result": "met"},
            {"criterion_id": "SYN-001-C2", "result": "unclear", "criterion_text": "private-rule"},
            {"criterion_id": "SYN-001-C3", "result": "unclear", "citation": {"excerpt": "private-citation"}},
        ],
    }
    items = [item for item in request_suggestions(db, case, result, get_principal(db, "nurse")) if item["message"]]

    def generate(client, schema, *, payload, **kwargs):
        assert "private-" not in str(payload)
        record, = payload["records"]
        assert record["finding"] == "unclear"
        assert record["criteria"] == [policy.criteria[1].text]
        raise AnalysisUnavailable("Offline")

    monkeypatch.setattr(OllamaClient, "generate", generate)
    draft = compose_draft(db, case, result, items, None)
    assert draft["source"] == "template"
    text = draft["message"]
    assert "six completed weeks" in text and "reply with the document name and page number" in text
    assert "PDF" not in text and "private-" not in text and "summary" not in text
    assert "identifying" not in text


@pytest.mark.parametrize("error", ["missing", "repeated", "extra"])
def test_unverified_generation_falls_back_to_complete_selection(packet, monkeypatch, error):
    db, case, _ = packet
    items = request_suggestions(db, case, {}, get_principal(db, "physician"))

    def generate(client, schema, *, payload, **kwargs):
        note = {"record_number": 1, "wording_number": 1}
        invalid = {"record_number": 2, "wording_number": 999}
        choices = {"missing": [note], "repeated": [note, note], "extra": [note, invalid]}
        return schema(opening="To help us review", choices=choices[error])

    monkeypatch.setattr(OllamaClient, "generate", generate)
    draft = compose_draft(db, case, {}, items, None)
    assert draft["source"] == "template"
    assert "Send labs" not in draft["message"]
    assert "1. The clinician’s note requesting" in draft["message"] and "2. A summary of the conservative care" in draft["message"]


def test_single_selected_summary_does_not_add_a_different_criterion(packet, monkeypatch):
    db, case, _ = packet
    summary = request_suggestions(db, case, {}, get_principal(db, "nurse"))[-1]

    def generate(client, schema, *, payload, **kwargs):
        record, = payload["records"]
        assert "episode" not in str(payload)
        return schema(opening="To help us review", choices=[{"record_number": 1, "wording_number": 1}])

    monkeypatch.setattr(OllamaClient, "generate", generate)
    draft = compose_draft(db, case, {}, [summary], None)
    assert draft["source"] == "ai"
    assert "1. Conservative care summary." in draft["message"] and "clinician" not in draft["message"]


def test_stale_or_oversize_selection_stops_before_inference(packet, monkeypatch):
    db, case, policy = packet
    items = request_suggestions(db, case, {}, get_principal(db, "nurse"))
    monkeypatch.setattr(OllamaClient, "generate", lambda *a, **kw: pytest.fail("Unexpected inference"))
    monkeypatch.setattr("app.services.information_requests.draft.published_policies", lambda db: ())
    with pytest.raises(WorkflowError, match="stale_suggestions"):
        compose_draft(db, case, {}, items, None)
    rules = tuple(replace(rule, text="x" * 1000, any_of=()) for rule in policy.criteria)
    monkeypatch.setattr("app.services.information_requests.draft.published_policies", lambda db: (replace(policy, criteria=rules),))
    with pytest.raises(ValueError, match="message limit"):
        compose_draft(db, case, {}, items, None)
