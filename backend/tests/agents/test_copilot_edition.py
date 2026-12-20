"""Copilot must keep the policy edition used by the original review."""

import pytest

from app.agents.copilot import agent
from app.database.models import PolicyVersion
from app.services.policies.search import load_policies


@pytest.mark.parametrize("status", ["published", "retired"])
def test_exact_library_edition_only(sessions, status, monkeypatch):
    bundled = load_policies()[0]
    ref = {key: getattr(bundled, key) for key in ("id", "version", "plan_id", "source")}
    ref["path"] = "library/original"
    definition = {
        "policy_id": bundled.id, "version": bundled.version, "plan_id": bundled.plan_id,
        "source": bundled.source, "criteria": [{"page": 2, "supporting_pages": [3]}],
    }
    monkeypatch.setattr(agent, "load_policies", lambda: pytest.fail("No bundled substitution"))
    with sessions.begin() as db:
        original = PolicyVersion(id="original", filename="policy.pdf", data=b"", status=status,
                                 definition=definition, pages=["Cover", "Original rule", "Exception"])
        db.add(original)
        db.flush()
        passages = agent._policy(db, {"policy": ref})
        assert [(p.page, p.text) for p in passages] == [(2, "Original rule"), (3, "Exception")]
        for field, value in (("path", "library/missing"), ("version", "other"),
                             ("source", "cms"), ("plan_id", "different"), ("id", "other")):
            assert agent._policy(db, {"policy": {**ref, field: value}}) == []
        original.status = "draft"
        assert agent._policy(db, {"policy": ref}) == []


def test_bundled_identity_and_path(monkeypatch):
    bundled = load_policies()[0]
    ref = {key: getattr(bundled, key) for key in ("id", "version", "plan_id", "source")}
    monkeypatch.setattr(agent, "load_rules", lambda policy, reader: [policy.path])
    assert agent._policy(None, {"policy": ref}) == [bundled.path]
    assert agent._policy(None, {"policy": {**ref, "path": bundled.path}}) == [bundled.path]
    assert agent._policy(None, {"policy": {**ref, "path": "wrong.pdf"}}) == []
