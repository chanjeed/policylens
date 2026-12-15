"""An isolated application database and demo sessions for API tests."""

import os

from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.session import Base, get_session
from app.main import app
from app.observability import telemetry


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


@pytest.fixture
def sessions(monkeypatch):
    if not os.getenv("LIVE_COPILOT"):
        # Synthetic application fixtures use a deterministic local extractor.
        monkeypatch.setattr("app.privacy.local_ner.mask_entities",
                            lambda text: text.replace("Jane Doe", "[redacted]"))
    monkeypatch.setenv("POLICYLENS_DEMO_ACCOUNTS", "1")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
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
        status = client.post("/api/session", json={"account": account})
        assert status.status_code == 200, status.text
        return client

    try:
        yield login
    finally:
        for client in clients:
            client.close()
