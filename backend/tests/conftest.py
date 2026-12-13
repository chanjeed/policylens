"""An isolated application database and demo sessions for API tests."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_session
from app.main import app


@pytest.fixture
def sessions(monkeypatch):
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
