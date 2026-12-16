"""Exercise the synthetic administration walkthrough without a model or live DB."""

from pathlib import Path

import pytest
from sqlalchemy import select

from app.database.models import Analysis, Audit, Case, Job, PolicyChunk, PolicyVersion, now
from app.libs.ai.model_client import AnalysisUnavailable
from app.privacy import dataset_root


PDF = dataset_root() / "synthetic_policies/Training-MRI.pdf"


@pytest.fixture
def demo(sessions, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import policy_demo

    return policy_demo


def test_training_walkthrough(demo, sessions, user, monkeypatch):
    def offline(*args, **kwargs):
        raise AnalysisUnavailable("Local keyword test")

    monkeypatch.setattr("app.routers.policies.embedding_functions", offline)
    data = PDF.read_bytes()
    admin = user("systemadmin")
    with sessions.begin() as db:
        other = PolicyVersion(filename="other.pdf", data=data, definition={}, status="draft")
        db.add(other)
        demo.apply(db, "seed", data)
        row = demo.managed_policy(db)
        path = f"/api/policies/{row.id}"
    detail = admin.get(path).json()
    assert detail["status"] == "draft"
    assert admin.get(path + "/pdf").content == data
    assert [rule["id"] for rule in detail["definition"]["criteria"]] == ["TR-01", "TR-02"]
    search = admin.post(path + "/search", json={"query": "supporting report"}).json()
    assert search["hits"][0]["page"] == 1
    for action, expected in (("publish", "published"), ("retire", "retired"), ("publish", "published")):
        body = {"revision": detail["revision"]}
        if action == "publish":
            body["confirmed"] = True
        detail = admin.post(f"{path}/{action}", json=body).json()
        assert detail["status"] == expected
    with sessions.begin() as db:
        demo.apply(db, "seed", data)
        assert demo.managed_policy(db).id == row.id
        assert demo.managed_policy(db).status == "published"
        db.add(PolicyChunk(edition=row.id, profile="test", ordinal=1, page=1, body="excerpt", embedding=[1.0]))
        demo.apply(db, "reset", data)
    with sessions() as db:
        fresh = demo.managed_policy(db)
        assert fresh.id != row.id and fresh.status == "draft"
        assert db.get(PolicyVersion, other.id)
        assert not db.get(PolicyVersion, row.id)
        assert not db.scalar(select(PolicyChunk))
        assert db.scalar(select(Audit.id).where(Audit.action == "policy_demo_reset"))


def test_foreign_draft_and_disabled_demo(demo, sessions, monkeypatch):
    data = PDF.read_bytes()
    with sessions.begin() as db:
        db.add(demo.training_draft(data))
    for action in ("seed", "reset"):
        with pytest.raises(ValueError, match="unmanaged"), sessions.begin() as db:
            demo.apply(db, action, data)
    monkeypatch.delenv("POLICYLENS_DEMO_ACCOUNTS")
    with pytest.raises(ValueError, match="local demo"), sessions.begin() as db:
        demo.apply(db, "reset", data)


@pytest.mark.parametrize("linked", [True, False])
def test_reset_protects_cases_and_work_in_progress(demo, sessions, linked):
    data = PDF.read_bytes()
    with sessions.begin() as db:
        demo.apply(db, "seed", data)
        row = demo.managed_policy(db)
        case = Case(provider_id="provider-demo", plan_id="TRAINING", deadline_at=now())
        db.add(case)
        db.flush()
        if linked:
            db.add(Analysis(case_id=case.id, document_version=1,
                            result={"policy": {"path": f"library/{row.id}"}}))
        else:
            db.add(Job(case_id=case.id, document_version=1, status="running"))
    with pytest.raises(ValueError, match="case"), sessions.begin() as db:
        demo.apply(db, "reset", data)
    with sessions() as db:
        assert demo.managed_policy(db).id == row.id
        assert db.get(Case, case.id)
