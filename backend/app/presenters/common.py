"""Shared case status, timestamp and redaction helpers."""

from datetime import UTC, datetime

from app.database.models import Case
from ..privacy import known_identifiers, sanitize_text


FINAL_STATUSES = {"approved", "denied", "partial", "partially_approved", "withdrawn"}


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def redact(case: Case, text: str) -> str:
    identifiers = known_identifiers(case.member_id, case.provider_id, case.extracted)
    return sanitize_text(text, identifiers, reference_date=case.received_at)
