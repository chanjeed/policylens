"""An isolated application database and demo sessions for API tests."""

import secrets
from unittest.mock import Mock

from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.paths import BACKEND_ROOT
from app.database.models import User
from app.database.session import Base, get_session
from app.main import app
from app.observability import telemetry
from app.services.auth import hash_password


@pytest.fixture(autouse=True)
def isolate_copilot_provider(monkeypatch):
    # Running tests inside a configured demo API must never trigger paid chat requests.
    monkeypatch.delenv("POLICYLENS_COPILOT_PROVIDER", raising=False)
    # Tests using SDK transport doubles opt in explicitly, independent of deployment settings.
    monkeypatch.delenv("POLICYLENS_COPILOT_ENGINE", raising=False)


@pytest.fixture
def exporter(monkeypatch):
    provider = TracerProvider(shutdown_on_exit=False)
    memory = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    monkeypatch.setattr(telemetry, "_tracer", lambda: provider.get_tracer("policylens"))
    try:
        yield memory
    finally:
        provider.shutdown()


@pytest.fixture(scope="session")
def demo_password():
    return secrets.token_urlsafe(32)


@pytest.fixture(scope="session")
def demo_password_hash(demo_password):
    return hash_password(demo_password)


@pytest.fixture(scope="session")
def demo_users(demo_password_hash):
    # Reuse the original directory without inserting legacy rows into the new schema.
    scripts = ScriptDirectory(str(BACKEND_ROOT / "alembic"))
    connection = Mock()
    scripts.get_revision("0014_users").module.seed_users(connection)
    return [
        dict(row, username=row["account"], password_hash=demo_password_hash)
        for row in connection.execute.call_args.args[1]
    ]


@pytest.fixture
def sessions(monkeypatch, demo_users):
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(User.__table__.insert(), demo_users)
    factory = sessionmaker(engine, expire_on_commit=False)

    def test_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = test_session
    try:
        yield factory
    finally:
        app.dependency_overrides.pop(get_session)
        engine.dispose()


@pytest.fixture
def user(sessions):
    clients = []

    def login(account):
        client = TestClient(app)
        clients.append(client)
        status = client.post("/api/session", json={"username": account})
        assert status.status_code == 200
        return client

    try:
        yield login
    finally:
        for client in clients:
            client.close()
