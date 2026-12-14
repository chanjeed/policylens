"""Shared case status, timestamp and redaction helpers."""

from datetime import UTC, datetime

from app.database.models import Case
from app.services.policies.search import demo_titles
from ..privacy import known_identifiers, sanitize_text


FINAL_STATUSES = {"approved", "denied", "partial", "partially_approved", "withdrawn"}


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def redact(case: Case, text: str, *, review_text: bool = False) -> str:
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
    # Only the built-in vocabulary can bypass the name heuristic. Identifiers still take priority.
    return sanitize_text(text, identifiers, reference_date=case.received_at,
                         recognized_titles=demo_titles() if review_text else ())
