"""History-only demo imports are isolated from normal submissions and analysis."""

from datetime import UTC, date, datetime
import json

import pytest
from sqlalchemy import select

from app.cli.patient_demo import seed_patient_demo
from app.database.models import Analysis, Case, Document, HistoricalDecision, Job, Patient, Submission


@pytest.fixture
def manifest(tmp_path, sessions):
    path = tmp_path / "pa_requests/generated/manifest.jsonl"
    path.parent.mkdir(parents=True)
    rows = []
    with sessions.begin() as db:
        for number in ("399", "421", "422", "435", "498"):
            db.add(Patient(id=f"member-{number}", first_name="Demo", last_name="Example",
                           birth_date=date(1980, 1, 1), gender="F"))
            rows.append({
                "case_id": f"PA-00{number}", "member_id": f"member-{number}", "duplicate_of": None,
                "first_received_at": "2025-01-02T00:00:00Z", "due_at": "2025-01-09T00:00:00Z",
                "service_code": "SYN-SVC-001", "plan_id": "DEMO-HEALTH", "policy_id": "SYN-001",
                "urgency": "standard", "channel": "portal", "encounter_id": f"demo-{number}",
                "provider_npi": "demo", "service_date": "2025-01-12", "diagnosis_codes": ["M54.5"],
            })
        db.flush()
        for member, code, decision, day in (
            ("399", "001", "approved", 1), ("421", "001", "approved", 2),
            ("422", "001", "denied", 1), ("435", "010", "partial", 1),
            ("498", "014", "approved", 1), ("498", "004", "approved", 1),
        ):
            db.add(HistoricalDecision(
                id=f"{member}-{code}", patient_id=f"member-{member}", service_code=f"SYN-SVC-{code}",
                service_name="Lumbar MRI" if code == "001" else "Demo service", decision=decision,
                decision_date=datetime(2025, 1, day, tzinfo=UTC), reason="Synthetic history",
            ))
    rows.append({**rows[0], "duplicate_of": "original", "member_id": "ignored"})
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return tmp_path


def test_history_examples_are_repeatable_and_visible_to_reviewers(manifest, sessions, user):
    with sessions.begin() as db:
        existing = Case(provider_id="provider-demo", external_id="PA-00399",
                        deadline_at=datetime(2025, 1, 9, tzinfo=UTC))
        db.add(existing)
        assert seed_patient_demo(db, manifest) == 5
    with sessions.begin() as db:
        assert seed_patient_demo(db, manifest) == 0
        assert len(db.scalars(select(Case)).all()) == 6
        assert db.get(Case, existing.id).member_id is None
        for model in (Job, Submission, Analysis, Document):
            assert db.scalar(select(model)) is None

    nurse = user("nurse")
    cases = {c["external_id"]: c["id"] for c in nurse.get("/api/cases").json()["cases"]}
    assert set(cases) == {"PA-00399", "PA-99399", "PA-99421", "PA-99422", "PA-99435", "PA-99498"}
    for ref, count in (("PA-99399", 1), ("PA-99421", 0), ("PA-99498", 2)):
        detail = nurse.get(f"/api/cases/{cases[ref]}").json()
        assert detail["patient_context"]["total"] == count
        assert not detail["documents"] and not detail.get("clinical_summary")
    path = f"/api/cases/{cases['PA-99422']}"
    denied = user("physician").get(path).json()["patient_context"]["decisions"]
    assert [(d["service_name"], d["decision"]) for d in denied] == [("Lumbar MRI", "denied")]
    assert user("provider").get(path).status_code == 404


def test_inconsistent_history_rolls_back_the_entire_demo(manifest, sessions):
    with sessions.begin() as db:
        db.get(HistoricalDecision, "498-004").decision = "denied"
    with pytest.raises(ValueError, match="patient_seed"), sessions.begin() as db:
        seed_patient_demo(db, manifest)
    with sessions() as db:
        assert db.scalar(select(Case)) is None


def test_rerun_preserves_a_corrected_member(manifest, sessions):
    with sessions.begin() as db:
        seed_patient_demo(db, manifest)
        case = db.scalar(select(Case).where(Case.external_id == "PA-99399"))
        case.member_id = "corrected"
    with pytest.raises(ValueError, match="Conflicting demo case"), sessions.begin() as db:
        seed_patient_demo(db, manifest)
    with sessions() as db:
        assert db.get(Case, case.id).member_id == "corrected"
