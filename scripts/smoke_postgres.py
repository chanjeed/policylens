"""Check the HTTP intake and deadline contracts on a migrated, isolated PostgreSQL database."""

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database.session import engine
from app.main import app
from app.services.policies.search import Passage, rank_passages


def verify_ranking() -> None:
    passages = [
        Passage("matched", "document-a", 1, "Completed six weeks of physical therapy."),
        Passage("unrelated", "document-b", 2, "Scheduled a nutrition visit."),
    ]

    def test_vectors(texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] if "therapy" in text else [0.0, 1.0] for text in texts]

    for mode in ("fts", "bm25"):
        results = rank_passages(["physical therapy"], passages, test_vectors, mode=mode, limit=1)
        assert results == [[passages[0]]], f"Unexpected search contract result for {mode}"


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
    verify_ranking()
    print("PostgreSQL and pgvector ready. FAX and JSON keep one case, two submissions and a 72-hour deadline.")
    print("PostgreSQL FTS, pgvector scoring and BM25 ranking passed with deterministic test vectors.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", type=Path, default=Path(".artifacts/demo"))
    verify(parser.parse_args().demo)
