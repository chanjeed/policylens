"""Workspace tool results use the caller's authorized database rows."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.agents.copilot import workspace_tools
from app.core.errors import WorkflowError
from app.database.models import PolicyVersion
from app.services.auth import get_principal


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session


def ask(db, scope, tool, *, account="systemadmin", status="", terms=()):
    plan = SimpleNamespace(tool=tool, status=status, terms=terms)
    return workspace_tools.read(db, get_principal(db, account), scope, "training", plan)


def test_policy_status_codes_and_late_criterion(db):
    criteria = [{"id": f"C{i}", "page": i, "text": "Review"} for i in range(1, 6)]
    criteria.append({"id": "C6", "page": 9, "text": "Therapy", "required_documents": ["Exam report"]})
    db.add_all([
        PolicyVersion(id="training", status="published", filename="policy.pdf", data=b"", definition={
            "title": "Draft protocol updates", "plan_id": "DEMO", "service_codes": ["MRI-42"],
            "criteria": criteria, "limitations": "Adults only",
        }),
        PolicyVersion(id="draft", status="draft", filename="draft.pdf", data=b"", definition={}),
    ])
    db.flush()
    assert [row["id"] for row in ask(db, "library", "search", status="draft")[1:]] == ["draft"]
    assert ask(db, "library", "search", terms=["mri-42"])[1]["id"] == "training"
    assert "MRI-42" in ask(db, "policy", "coverage")[0]["text"]
    assert "Adults only" in ask(db, "policy", "limitations")[0]["text"]
    general = ask(db, "policy", "criteria")
    assert "6 criteria" in general[0]["text"]
    assert len(general[1:]) == 5
    focused = ask(db, "policy", "criteria", terms=["therapy", "EXAM"])
    assert focused[1:] == [{"text": "p. 9 · Therapy\nDocuments: Exam report"}]
    assert "No matching" in ask(db, "policy", "criteria", terms=["unknown"])[0]["text"]


def test_operations_uses_aggregate_snapshot(db, monkeypatch):
    data = SimpleNamespace(generated_at=datetime(2026, 6, 1, tzinfo=UTC), overdue=3, due_24h=1, needs_review=4,
                           jobs=SimpleNamespace(queued=8, running=2, failed=0), trend=[2, *([0] * 22), 7])
    monkeypatch.setattr(workspace_tools, "snapshot", lambda session: data)
    backlog = ask(db, "operations", "backlog")[0]["text"]
    assert "Overdue: 3" in backlog and "8 queued" in backlog
    trend = ask(db, "operations", "trend")[0]["text"]
    assert "9 analyses completed" in trend and "7, compared with 2" in trend


@pytest.mark.parametrize("scope,tool,account", [
    ("library", "search", "provider"),
    ("policy", "criteria", "nurse"),
    ("operations", "backlog", "intake"),
])
def test_scope_restrictions(db, scope, tool, account):
    with pytest.raises(WorkflowError) as error:
        ask(db, scope, tool, account=account)
    assert error.value.status_code == 403
