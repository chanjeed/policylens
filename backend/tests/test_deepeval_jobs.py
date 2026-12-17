from datetime import datetime, timezone

import pytest

from app.services import deepeval_jobs as jobs

URL = "/api/operations/quality/deepeval"
BODY = dict(case_limit=2, confirmed_generator=jobs.release.CHAT, confirmed_judge="gpt-test")


def test_counts_migration_preserves_legacy_runs():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine, text
    from app.core.paths import BACKEND_ROOT

    scripts = ScriptDirectory(str(BACKEND_ROOT / "alembic"))
    migration = scripts.get_revision("0017_deepeval_counts").module
    with create_engine("sqlite://").begin() as db, Operations.context(MigrationContext.configure(db)):
        scripts.get_revision(migration.down_revision).module.upgrade()
        db.execute(text("""INSERT INTO deepeval_runs
            (id, started_at, state, completed, total, criteria, generator, judge, means)
            VALUES ('old', CURRENT_TIMESTAMP, 'saved', 1, 1, 3, 'test', 'test', '{}')"""))
        migration.upgrade()
        assert db.execute(text("SELECT id, means, score_counts FROM deepeval_runs")).one() == ("old", "{}", None)
        db.execute(text("UPDATE deepeval_runs SET score_counts = '{}'"))
        with pytest.raises(RuntimeError, match="Preserve"):
            migration.downgrade()


@pytest.fixture
def pending(sessions, monkeypatch):
    queue = []

    class Deferred:
        def __init__(self, target, args, **kwargs):
            self.run = lambda: target(*args)

        def start(self):
            queue.append(self.run)

    monkeypatch.setattr(jobs, "SessionLocal", sessions)
    monkeypatch.setattr(jobs, "Thread", Deferred)
    monkeypatch.setattr(jobs, "configuration", lambda: ("gpt-test", None))
    return queue


def test_admin_only_and_server_confirmation(user, pending):
    nurse = user("nurse")
    assert nurse.get(URL).status_code == nurse.post(URL, json=BODY).status_code == 403
    admin = user("systemadmin")
    for key in ("confirmed_generator", "confirmed_judge"):
        assert admin.post(URL, json={**BODY, key: "other"}).status_code == 409
    for size in (0, 201, True):
        assert admin.post(URL, json=dict(BODY, case_limit=size)).status_code == 422
    assert not pending


def test_history_pages_keep_active_run_visible(user, pending, sessions):
    admin = user("systemadmin")
    empty = admin.get(URL, params={"page": 3}).json()
    assert empty["page"] == 1 and empty["total"] == 0 and empty["history"] == []
    for params in ({"page": 0}, {"page_size": 11}):
        assert admin.get(URL, params=params).status_code == 422
    with sessions.begin() as db:
        for i in range(26):
            db.add(jobs.DeepEvalRun(id=f"old-{i:02}", started_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                                    state="saved", total=1, generator="review", judge="test"))
    run = admin.post(URL, json=BODY).json()
    first = admin.get(URL).json()
    assert first["total"] == 27 and first["page_size"] == len(first["history"]) == 10
    assert first["history"][0]["id"] == run["id"]
    last = admin.get(URL, params={"page": 3, "page_size": 10}).json()
    assert last["active"]["id"] == run["id"]
    assert [r["id"] for r in last["history"]] == [f"old-{i:02}" for i in range(6, -1, -1)]
    assert len(admin.get(URL, params={"page": 2, "page_size": 25}).json()["history"]) == 2
    assert len(admin.get(URL, params={"page_size": 50}).json()["history"]) == 27


def test_progress_and_history(user, pending, monkeypatch):
    admin = user("systemadmin")

    def latest():
        return admin.get(URL).json()["history"][0]

    def score(run):
        yield [dict.fromkeys(jobs.METRICS, 0)]
        assert latest()["completed"] == 1
        yield [dict.fromkeys(jobs.METRICS, 1)] * 3

    monkeypatch.setattr(jobs, "batches", score)
    started = admin.post(URL, json=BODY)
    assert started.status_code == 202
    assert admin.post(URL, json=BODY).status_code == 409
    pending.pop()()
    row = latest()
    assert row["state"] == "saved" and row["criteria"] == 4
    assert row["means"] == dict.fromkeys(jobs.METRICS, 0.75)
    assert row["score_counts"] == dict.fromkeys(jobs.METRICS, [1] + [0] * 99 + [3])

    def fail(run):
        yield [dict.fromkeys(jobs.METRICS, 0.2)]
        raise ValueError("private clinical text")

    monkeypatch.setattr(jobs, "batches", fail)
    assert admin.post(URL, json=BODY).status_code == 202
    pending.pop()()
    history = admin.get(URL)
    assert "private clinical text" not in history.text
    failed, previous = history.json()["history"]
    assert failed["state"] == "failed" and failed["completed"] == 1
    assert previous == row


def test_restart_never_replays(user, pending, sessions):
    admin = user("systemadmin")
    assert admin.post(URL, json=BODY).status_code == 202
    with sessions.begin() as db:
        jobs.recover(db)
    assert admin.get(URL).json()["history"][0]["state"] == "failed"
    assert len(pending) == 1


def test_disabled(user, monkeypatch):
    monkeypatch.delenv("POLICYLENS_DEEPEVAL_JUDGE", raising=False)
    admin = user("systemadmin")
    assert admin.get(URL).json()["blocked"]
    assert admin.post(URL, json=BODY).status_code == 409


def test_isolated_scorer_readiness(monkeypatch, tmp_path):
    from evals import run_deepeval

    monkeypatch.setenv("POLICYLENS_DEEPEVAL_JUDGE", "gpt-4.1-mini")
    monkeypatch.setattr(jobs, "fixture_error", lambda: None)
    monkeypatch.setattr(jobs, "_api_key", lambda: "offline-test")
    monkeypatch.setattr(jobs, "find_spec", lambda name: None if name == "deepeval" else object())
    monkeypatch.setattr(run_deepeval, "SCORER", tmp_path / "missing")
    assert jobs.configuration()[1] is not None
    import sys
    from pathlib import Path
    monkeypatch.setattr(run_deepeval, "SCORER", Path(sys.executable))
    assert jobs.configuration() == ("gpt-4.1-mini", None)
    monkeypatch.setattr(jobs, "find_spec", lambda name: None)
    assert jobs.configuration()[1] is not None


def _offline_child(total, judge, pipe):
    assert judge == "gpt-test"
    for index in range(total):
        pipe.send([dict.fromkeys(jobs.METRICS, v) for v in (0.29, 0.5, 0.71)])
    pipe.close()


def _timeout_child(total, judge, pipe):
    pipe.send([dict.fromkeys(jobs.METRICS, 0.5)] * 3)
    pipe.send(None)
    pipe.close()


def test_judge_timeout_preserves_progress(user, pending, monkeypatch):
    monkeypatch.setattr(jobs, "_child", _timeout_child)
    admin = user("systemadmin")
    assert admin.post(URL, json=BODY).status_code == 202
    pending.pop()()
    run = admin.get(URL).json()["history"][0]
    assert run["state"] == "failed" and run["error"] == jobs.TIMED_OUT
    assert run["completed"] == 1 and run["criteria"] == 3
    assert not pending


def test_spawn_scoring_process(user, pending, monkeypatch):
    monkeypatch.setattr(jobs, "_child", _offline_child)
    admin = user("systemadmin")
    assert admin.post(URL, json=BODY).status_code == 202
    pending.pop()()
    run = admin.get(URL).json()["history"][0]
    assert run["state"] == "saved" and run["completed"] == 2
    assert run["means"] == dict.fromkeys(jobs.METRICS, 0.5)
    counts = run["score_counts"]["faithfulness"]
    assert counts[29] == counts[50] == counts[71] == 2
    assert sum(counts[50:]) == 4
