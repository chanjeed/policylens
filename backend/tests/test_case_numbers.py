from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from app.core.paths import BACKEND_ROOT
from app.database.models import Case, now


def test_number_backfill_preserves_demo_and_external_references():
    migration = ScriptDirectory(str(BACKEND_ROOT / "alembic")).get_revision("0018_case_numbers").module
    with create_engine("sqlite://").begin() as db, Operations.context(MigrationContext.configure(db)):
        db.execute(text("CREATE TABLE cases (id TEXT PRIMARY KEY, provider_id TEXT, external_id TEXT, received_at INT)"))
        db.execute(text("CREATE TABLE audit_events (case_id TEXT, actor_id TEXT, action TEXT)"))
        db.execute(text("INSERT INTO audit_events VALUES ('d','review-demo','demo_seed')"))
        db.execute(text("""INSERT INTO cases VALUES ('d','provider-demo','MRI-1045',3),
            ('fax','provider-demo',NULL,1), ('portal','other','MRI-1042',2)"""))
        migration.upgrade()
        assert db.execute(text("SELECT id, external_id, number FROM cases ORDER BY number")).all() == [
            ("d", "MRI-1045", 1045), ("fax", None, 1046), ("portal", "MRI-1042", 1047),
        ]
        assert db.scalar(text("SELECT last_number FROM case_number_counter")) == 1047


def test_rolled_back_case_does_not_consume_number(sessions):
    with sessions() as db:
        case = Case(provider_id="test", deadline_at=now())
        db.add(case)
        db.flush()
        assert case.case_number == "PA-0001042"
        db.rollback()
    with sessions.begin() as db:
        cases = [Case(provider_id="test", deadline_at=now()) for _ in range(2)]
        db.add_all(cases)
        db.flush()
        assert [c.case_number for c in cases] == ["PA-0001042", "PA-0001043"]


def test_portal_retry_keeps_reference_and_number(user):
    client = user("provider")
    body = {"external_id": "REF-abc", "case_number": "PA-9999999"}
    first = client.post("/api/intakes/json", json=body).json()
    retry = client.post("/api/intakes/json", json=body).json()
    assert first["id"] == retry["id"] == first["case_id"]
    assert first["external_id"] == "REF-abc"
    assert first["case_number"] == retry["case_number"] == "PA-0001042"
    assert client.get("/api/cases/" + first["id"]).json()["case_number"] == first["case_number"]
    assert client.get("/api/cases").json()["cases"][0]["case_number"] == first["case_number"]
