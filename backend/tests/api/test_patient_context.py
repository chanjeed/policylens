"""Receipt-time history, permission checks, and identity protection."""

from datetime import UTC, date, datetime, timedelta

from app.database.models import Case, HistoricalDecision, Patient
from app.privacy.db_names import load_names, mask_names


def test_reviewer_history_is_scoped_and_bounded(user, sessions):
    received = datetime(2024, 6, 1, tzinfo=UTC)
    with sessions.begin() as db:
        for key in ("one", "two"):
            db.add(Patient(id=key, first_name="Demo123", last_name="Example456",
                           birth_date=date(1984, 6, 2), gender="F"))
        db.flush()
        case = Case(member_id="one", provider_id="provider-demo", received_at=received,
                    deadline_at=received + timedelta(days=2))
        db.add(case)
        for i in range(-1, 8):
            db.add(HistoricalDecision(
                id=str(i), patient_id="two" if i == 7 else "one", service_code="SYN-SVC-001",
                service_name="Lumbar MRI", decision_date=received - timedelta(days=i),
                decision="approved", reason=f"Example {i}",
            ))
        db.flush()
        path = f"/api/cases/{case.id}"
        names = load_names(db)
        for spelling in ("Demo123 Example456", "demo example", "Example, Demo"):
            assert mask_names(spelling, names) == "[redacted]"

    for role in ("nurse", "physician"):
        result = user(role).get(path).json()["patient_context"]
        assert result["age"] == 39 and result["gender"] == "F"
        assert result["total"] == 6
        assert [item["reason"] for item in result["decisions"]] == [f"Example {i}" for i in range(1, 6)]
        assert "Demo123" not in str(result) and "1984" not in str(result)
    for role in ("intake", "provider"):
        response = user(role).get(path)
        assert response.status_code == 200 and "patient_context" not in response.json()
    assert user("systemadmin").get(path).status_code == 403


def test_unmatched_patient_does_not_expose_directory(user, sessions):
    with sessions.begin() as db:
        case = Case(member_id="not-in-directory", provider_id="provider-demo",
                    deadline_at=datetime(2025, 1, 1, tzinfo=UTC))
        db.add(case)
        db.flush()
        path = f"/api/cases/{case.id}"
    response = user("nurse").get(path)
    assert response.status_code == 200 and "patient_context" not in response.json()
