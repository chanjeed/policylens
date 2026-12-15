"""Synthetic directory import with a small local fixture and isolated SQLite."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.cli import patient_seed
from app.core.time import utc
from app.database.models import Case, HistoricalDecision, Patient


@pytest.fixture
def dataset(tmp_path, monkeypatch):
    monkeypatch.setattr(patient_seed, "PATIENT_COUNT", 1)
    monkeypatch.setattr(patient_seed, "DECISION_COUNT", 3)
    patients = tmp_path / "member_history/csv/patients.csv"
    patients.parent.mkdir(parents=True)
    patients.write_text(
        "Id,BIRTHDATE,FIRST,LAST,GENDER,ADDRESS\n"
        "test-member,2000-02-29,Demo,Example,F,unused\n", encoding="utf-8",
    )
    decisions = tmp_path / "historical_decisions/historical_decisions.csv"
    decisions.parent.mkdir()
    decisions.write_text(
        "case_id,member_id,service_code,decided_at,final_decision,reason,denial_reason\n"
        "a,test-member,SYN-SVC-001,2025-01-01T05:30:00+05:30,approved,eligible,\n"
        "b,test-member,SYN-SVC-002,2025-01-02T00:00:00Z,denied,generic,missing report\n"
        "c,test-member,SYN-SVC-003,2025-01-03T00:00:00Z,partial,reduced units,\n",
        encoding="utf-8",
    )
    return tmp_path


def test_seed_maps_only_directory_fields_and_preserves_decisions(sessions, dataset):
    with sessions.begin() as db:
        assert patient_seed.seed_patients(db, dataset) == (1, 3)
    with sessions.begin() as db:
        assert patient_seed.seed_patients(db, dataset) == (0, 0)
        patient = db.scalars(select(Patient)).one()
        assert (patient.id, patient.first_name, patient.last_name, patient.birth_date, patient.gender) == (
            "test-member", "Demo", "Example", date(2000, 2, 29), "F",
        )
        history = db.scalars(select(HistoricalDecision).order_by(HistoricalDecision.decision_date)).all()
        assert {item.patient_id for item in history} == {patient.id}
        assert [(item.id, item.decision, item.reason) for item in history] == [
            ("a", "approved", "eligible"), ("b", "denied", "missing report"),
            ("c", "partial", "reduced units"),
        ]
        assert (history[0].service_code, history[0].service_name) == ("SYN-SVC-001", "Lumbar MRI")
        assert utc(history[0].decision_date) == datetime(2025, 1, 1, tzinfo=UTC)
        assert db.scalar(select(Case)) is None


@pytest.mark.parametrize(("old", "new"), [
    ("a,test-member", "c,test-member"),
    ("a,test-member", "a,unknown"),
    ("SYN-SVC-001", "SYN-SVC-404"),
    ("05:30:00+05:30", "05:30:00"),
    ("approved", "unexpected"),
    ("eligible", ""),
    ("final_decision", "missing"),
])
def test_invalid_history_imports_nothing_and_masks_data(sessions, dataset, old, new):
    path = dataset / "historical_decisions/historical_decisions.csv"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError) as error, sessions.begin() as db:
        patient_seed.seed_patients(db, dataset)
    assert "test-member" not in str(error.value)
    with sessions() as db:
        assert db.scalar(select(Patient)) is None
        assert db.scalar(select(HistoricalDecision)) is None


def test_reject_incomplete_directory(sessions, dataset, monkeypatch):
    monkeypatch.setattr(patient_seed, "PATIENT_COUNT", 2)
    with pytest.raises(ValueError, match="Expected 2 records"), sessions.begin() as db:
        patient_seed.seed_patients(db, dataset)


def test_conflicting_history_rolls_back_new_patient_and_preserves_prior_data(sessions, dataset):
    with sessions.begin() as db:
        patient_seed.seed_patients(db, dataset)
    patients = dataset / "member_history/csv/patients.csv"
    history = dataset / "historical_decisions/historical_decisions.csv"
    for path in (patients, history):
        path.write_text(path.read_text(encoding="utf-8").replace("test-member", "other"), encoding="utf-8")
    with pytest.raises(ValueError, match="Conflicting record"), sessions.begin() as db:
        patient_seed.seed_patients(db, dataset)
    with sessions() as db:
        assert db.scalars(select(Patient.id)).one() == "test-member"
        assert db.get(HistoricalDecision, "a").patient_id == "test-member"
