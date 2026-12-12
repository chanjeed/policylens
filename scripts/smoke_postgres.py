"""Check the HTTP intake and deadline contracts on a migrated, isolated PostgreSQL database."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import engine
from app.main import app


def verify(demo: Path) -> None:
    if engine.dialect.name != "postgresql":
        raise RuntimeError("This smoke check requires a migrated PostgreSQL database")
    client = TestClient(app)
    client.get("/api/health").raise_for_status()
    client.post("/api/session", json={"account": "provider"}).raise_for_status()
    request = json.loads((demo / "portal.json").read_text())
    request["external_id"] = uuid4().hex
    request["submission_id"] = uuid4().hex
    with (demo / "fax.pdf").open("rb") as pdf:
        fax = client.post(
            "/api/intakes/fax",
            files={"file": ("fax.pdf", pdf, "application/pdf")},
            data={"external_id": request["external_id"], "urgency": "expedited"},
        )
    fax.raise_for_status()
    portal = client.post("/api/intakes/json", json=request)
    portal.raise_for_status()
    case_id = fax.json()["id"]
    assert portal.json()["id"] == case_id, "Cross-channel submission created a second case"
    repeated = client.post("/api/intakes/json", json=request)
    repeated.raise_for_status()
    assert repeated.json()["id"] == case_id, "Portal retry created a second case"
    with engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")) == 1
        assert db.scalar(text("SELECT count(*) FROM submissions WHERE case_id = :id"), {"id": case_id}) == 2
        received, due = db.execute(
            text("SELECT received_at, deadline_at FROM cases WHERE id = :id"), {"id": case_id}
        ).one()
        assert isinstance(received, datetime) and due - received == timedelta(hours=72)
    queue = client.get("/api/cases")
    queue.raise_for_status()
    assert any(row["id"] == case_id for row in queue.json()["cases"])
    print("PostgreSQL and pgvector ready. FAX and JSON keep one case, two submissions and a 72-hour deadline.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", type=Path, default=Path(".artifacts/demo"))
    verify(parser.parse_args().demo)
