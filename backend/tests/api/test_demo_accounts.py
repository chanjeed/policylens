"""The demo directory and active sessions read the same users."""

import secrets

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from fastapi.testclient import TestClient

from app.core.paths import BACKEND_ROOT
from app.database import session
from app.database.models import User
from app.main import app
from app.services.auth import revoke_account


def test_explicit_credentials_are_still_verified(sessions, demo_password):
    with TestClient(app) as client:
        assert client.get("/api/demo-accounts").status_code == 401
        assert client.post("/api/session", json={"account": "nurse"}).status_code == 422
        assert client.post("/api/session", json={"username": "unknown"}).status_code == 401
        wrong = client.post("/api/session", json={"username": "nurse", "password": secrets.token_urlsafe(32)})
        missing = client.post("/api/session", json={"username": "unknown", "password": demo_password})
        assert wrong.status_code == missing.status_code == 401
        assert wrong.json() == missing.json()
        assert client.get("/api/session").status_code == 401
        valid = client.post("/api/session", json={"username": "nurse", "password": demo_password})
        assert valid.status_code == 200


def test_demo_login_preserves_existing_and_unconfigured_password_hashes(sessions, demo_password_hash):
    with sessions.begin() as db:
        db.get(User, "nurse").password_hash = "!"
    with TestClient(app) as client:
        for username in ("nurse", "intake"):
            assert client.post("/api/session", json={"username": username}).status_code == 200
            assert client.get("/api/session").json()["account"] == username
    with sessions() as db:
        for username, expected in (("nurse", "!"), ("intake", demo_password_hash)):
            assert db.scalar(select(User.password_hash == expected).where(User.username == username))


def test_authenticated_directory_only_lists_enabled_demo_accounts(sessions, monkeypatch, demo_password):
    with TestClient(app) as client:
        names = client.get("/api/demo-usernames")
        assert names.status_code == 200
        assert names.json() == [
            "intake", "nurse", "physician", "second-physician", "provider", "other-provider", "systemadmin",
        ]
        login = client.post("/api/session", json={"username": "intake"})
        assert login.status_code == 200
        assert set(login.json()) == {"account", "role", "capabilities"}
        directory = client.get("/api/demo-accounts")
        assert directory.status_code == 200
        accounts = directory.json()
        assert [item["id"] for item in accounts] == names.json()
        assert all(set(item) == {"id", "label"} for item in accounts)

        with sessions.begin() as db:
            revoke_account(db, "nurse")
        assert client.get("/api/demo-accounts").json() == [item for item in accounts if item["id"] != "nurse"]
        assert client.get("/api/demo-usernames").json() == [name for name in names.json() if name != "nurse"]
        assert client.post("/api/session", json={"username": "nurse"}).status_code == 401
        revoked = client.post("/api/session", json={"username": "nurse", "password": demo_password})
        assert revoked.status_code == 401

        monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "0")
        assert client.get("/api/demo-usernames").json() == []
        assert client.post("/api/session", json={"username": "intake"}).status_code == 401
        assert client.get("/api/demo-accounts").status_code == 401
        disabled = client.post("/api/session", json={"username": "intake", "password": demo_password})
        assert disabled.status_code == 401


def test_invalid_roles_and_unscoped_providers_are_unavailable(sessions, user, demo_password, demo_password_hash):
    with sessions.begin() as db:
        db.add_all([
            User(account="unknown-role", username="unknown-role", password_hash=demo_password_hash,
                 label="Unknown", role="unknown"),
            User(account="no-provider", username="no-provider", password_hash=demo_password_hash,
                 label="Unscoped", role="provider", provider_id=" "),
        ])
    client = user("intake")
    available = {item["id"] for item in client.get("/api/demo-accounts").json()}
    for account in ("unknown-role", "no-provider"):
        assert account not in available
        assert account not in client.get("/api/demo-usernames").json()
        assert client.post("/api/session", json={"username": account}).status_code == 401
        denied = client.post("/api/session", json={"username": account, "password": demo_password})
        assert denied.status_code == 401


def test_database_user_login_assignment_role_change_and_revocation(sessions, user, demo_password_hash):
    with sessions.begin() as db:
        db.add(User(account="extra-reviewer", username="extra-login", password_hash=demo_password_hash,
                    label="Extra reviewer", role="physician"))
    reviewer = user("extra-login")
    names = reviewer.get("/api/demo-usernames").json()
    assert "extra-login" in names and "extra-reviewer" not in names
    assert reviewer.get("/api/session").json()["account"] == "extra-reviewer"
    intake = user("intake")
    assert {"id": "extra-reviewer", "label": "Extra reviewer"} in reviewer.get("/api/demo-accounts").json()
    assert {"account": "extra-reviewer", "role": "physician"} in intake.get("/api/cases/assignees").json()["assignees"]
    assert "decide" in reviewer.get("/api/session").json()["capabilities"]

    with sessions.begin() as db:
        db.get(User, "extra-reviewer").role = "nurse"
    profile = reviewer.get("/api/session").json()
    assert profile["role"] == "nurse"
    assert "decide" not in profile["capabilities"]
    assert "approve_clear" in profile["capabilities"]

    with sessions.begin() as db:
        revoke_account(db, "extra-reviewer")
    assert reviewer.get("/api/session").status_code == 401
    assert all(item["account"] != "extra-reviewer" for item in intake.get("/api/cases/assignees").json()["assignees"])


def test_users_migration_preserves_revoked_sessions(monkeypatch):
    engine = session.build_engine("sqlite://")
    monkeypatch.setattr(session, "engine", engine)
    config = Config()
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    try:
        command.upgrade(config, "0013_decision_feedback")
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO api_auth_state (account, generation, disabled) VALUES (?, ?, ?)",
                ("nurse", 9, True),
            )
        command.upgrade(config, "0014_users")
        with engine.connect() as connection:
            assert connection.exec_driver_sql("SELECT count(*) FROM users").scalar_one() == 7
            assert inspect(connection).get_foreign_keys("api_auth_state")[0]["referred_table"] == "users"
            assert connection.exec_driver_sql(
                "SELECT generation, disabled FROM api_auth_state WHERE account = 'nurse'"
            ).one() == (9, True)
        command.upgrade(config, "0015_user_credentials")
        command.upgrade(config, "0015_user_credentials")
        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT count(*) FROM users WHERE username = account AND password_hash = '!'"
            ).scalar_one() == 7
            assert any(
                index["unique"] and index["column_names"] == ["username"]
                for index in inspect(connection).get_indexes("users")
            )
            assert connection.exec_driver_sql(
                "SELECT generation, disabled FROM api_auth_state WHERE account = 'nurse'"
            ).one() == (10, True)
    finally:
        engine.dispose()
