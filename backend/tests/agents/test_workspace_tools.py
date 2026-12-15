"""Workspace tool results use the caller's authorized database rows."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import IntegrityError

from app.agents.copilot import workspace_tools
from app.core.errors import WorkflowError
from app.database.models import Case, PolicyVersion
from app.services.auth import ACCOUNTS


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session


def ask(db, scope, tool, *, account="systemadmin", status="", expedited=False, terms=()):
    plan = SimpleNamespace(tool=tool, status=status, expedited=expedited, terms=terms)
    return workspace_tools.read(db, ACCOUNTS[account], scope, "training", plan)


def test_queue_boundaries_and_provider_isolation(db, monkeypatch):
    current = datetime(2026, 6, 1, tzinfo=UTC)
    monkeypatch.setattr(workspace_tools, "now", lambda: current)
    for key, hours in (("late", -2), ("now", 0), ("soon", 1), ("day", 24), ("later", 25)):
        db.add(Case(id=key, provider_id="provider-demo", urgency="standard" if key == "soon" else "expedited",
                    deadline_at=current + timedelta(hours=hours), member_id="PRIVATE"))
    db.add_all([
        Case(id="other", provider_id="provider-other", deadline_at=current),
        Case(id="closed", provider_id="provider-demo", status="approved", deadline_at=current),
        Case(id="merged", provider_id="provider-demo", merged_into="soon", deadline_at=current),
    ])
    db.flush()

    def linked(tool, **kwargs):
        facts = ask(db, "queue", tool, account="provider", **kwargs)
        assert "PRIVATE" not in str(facts)
        assert facts[0]["text"].startswith(f"{len(facts) - 1} open")
        return [row["id"] for row in facts[1:]]

    assert linked("priority") == ["late", "now", "soon", "day", "later"]
    assert linked("overdue") == ["late", "now"]
    assert linked("upcoming") == ["soon", "day"]
    assert linked("risk", expedited=True) == ["late", "now", "day"]
    full = ask(db, "queue", "priority", account="nurse")
    assert full[0]["text"].startswith("6 open cases")
    assert len(full[1:]) == 5


def test_deadline_required_by_database(db):
    db.add(Case(provider_id="provider-demo", deadline_at=None))
    with pytest.raises(IntegrityError, match="deadline_at"):
        db.flush()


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
    ("queue", "priority", "systemadmin"),
    ("library", "search", "provider"),
    ("policy", "criteria", "nurse"),
    ("operations", "backlog", "intake"),
])
def test_scope_restrictions(db, scope, tool, account):
    with pytest.raises(WorkflowError) as error:
        ask(db, scope, tool, account=account)
    assert error.value.status_code == 403
