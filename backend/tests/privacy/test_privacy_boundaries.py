"""Behavior shared by document masking, role checks and audit storage."""

import pytest
from sqlalchemy import select

from app.database.models import Audit
from app.privacy import sanitize_text
from app.services import auth
from app.services.audit import audit


@pytest.mark.parametrize("birthday,expected", [
    ("1936-01-02", "age 89 years"),
    ("1936-01-01", "[age redacted]"),
    ("2026-01-02", "[age redacted]"),
])
def test_birth_dates_are_not_clinical_intervals(birthday, expected):
    text = f"DOB: {birthday}\nvisit 2025-12-31 to 2026-01-01"
    assert sanitize_text(text, reference_date="2026-01-01") == f"DOB: {expected}\nvisit day -1 to day 0"


def test_known_identifiers_take_priority_over_recognized_titles():
    assert sanitize_text("Clinical Notes", identifiers=("Clinical Notes",)) == "[redacted]"
    assert sanitize_text("Clinical Notes") == "Clinical Notes"


def test_session_expiry_and_sign_out_are_independent(sessions, monkeypatch, demo_password):
    with sessions.begin() as db:
        monkeypatch.setattr(auth.time, "time", lambda: 1000)
        principal, cookie = auth.start_session(db, "nurse", demo_password)
        assert principal.permits("review_documents")
        assert not principal.permits("unmask")
        monkeypatch.setattr(auth.time, "time", lambda: 1000 + auth.SESSION_SECONDS - 1)
        assert auth.authenticate(db, cookie) == principal
        monkeypatch.setattr(auth.time, "time", lambda: 1000 + auth.SESSION_SECONDS)
        assert auth.authenticate(db, cookie) is None
        _, current = auth.start_session(db, "nurse", demo_password)
        auth.end_sessions(db, "nurse")
        assert auth.authenticate(db, current) is None


def test_audit_lifetime_follows_the_calling_transaction(sessions):
    with sessions() as db:
        event = audit(db, actor_id="nurse", actor_role="nurse", action="unmask", outcome="denied")
        db.flush()
        assert db.scalar(select(Audit)) is event
        db.rollback()
    with sessions() as db:
        assert db.scalar(select(Audit)) is None
