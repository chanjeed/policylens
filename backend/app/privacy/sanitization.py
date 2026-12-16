"""Mask direct identifiers and express clinical dates relative to a reference date."""

import re
import unicodedata
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from app.privacy.identifiers import corpus_name_pattern, known_identifiers

_JP_DASH = r"[-‐‑–—―−ー]"
_JP_PHONE = re.compile(
    rf"(?<![a-zA-Z0-9])0(?:[5789]0{_JP_DASH}\d{{4}}{_JP_DASH}\d{{4}}"
    rf"|[1-9]{_JP_DASH}\d{{4}}{_JP_DASH}\d{{4}}"
    rf"|[1-9]\d{_JP_DASH}\d{{3}}{_JP_DASH}\d{{4}}"
    rf"|[1-9]\d{{2}}{_JP_DASH}\d{{2}}{_JP_DASH}\d{{4}}"
    rf"|[1-9]\d{{3}}{_JP_DASH}\d{_JP_DASH}\d{{4}}"
    rf"|(?:120|570|990){_JP_DASH}\d{{3}}{_JP_DASH}\d{{3}}"
    rf"|800{_JP_DASH}\d{{3}}{_JP_DASH}\d{{4}})(?![a-zA-Z0-9])"
)

STRUCTURED_CONTACTS = (
    _JP_PHONE,
    re.compile(r"\b[^\W_][\w.+%-]*@[\w.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"\b[0-9a-f]{8}[-– ][0-9a-f]{4}[-– ][0-9a-f]{4}[-– ][0-9a-f]{4}[-– ][0-9a-f]{12}\b", re.I),
    re.compile(r"\b\d{3}[- .]\d{2}[- .]\d{4}\b"),
    re.compile(r"(?<!\w)(?:\+?1[-. ]?)?(?:\(\d{3}\)|\d{3})[-. ]\d{3}[-. ]\d{4}(?!\w)"),
    re.compile(r"(?<![\w-])\d{9,}(?![\w-])"),
    re.compile(
        r"\b\d{1,6}\s+(?:[A-Za-z0-9.-]+\s+){1,5}"
        r"(?:St(?:reet)?|Ave(?:nue)?|Rd|Road|Ln|Lane|Dr|Drive|Blvd|Boulevard|"
        r"Ct|Court|Way|Pl|Place|Ter|Terrace)\b(?:[.,]?\s+(?:Apt|Suite|Unit)\s+\w+)?",
        re.I,
    ),
    re.compile(r"\b(?:https?://|www\.)\S+|\b(?:\d{1,3}\.){3}\d{1,3}\b", re.I),
    re.compile(r"\b(?:CASE-SYN-\d{3}-[A-Z]|(?:PA|FAX)-\d{4,})\b", re.I),
)
CONTACT_PATTERNS = (*STRUCTURED_CONTACTS,
    re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Doctor)\.?\s+[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,2}\b"),
)
LABEL_PATTERN = re.compile(
    r"(?im)^([ \t]*(?:(?:synthetic |ordering )?(?:patient|member|provider)"
    r"(?:[ \t]+(?:name|id|identifier|npi))?|"
    r"full name|first name|last name|mrn|ssn|address|e-mail|email|phone|fax number|zip|"
    r"policyholder|insurance number|account number|medical record number)"
    r"[ \t]*(?:[:#=][ \t]*|[ \t]*\n[ \t]*))[^\n]+"
)
INLINE_LABEL_PATTERN = re.compile(
    r"(?i)(\b(?:patient name|member name|provider name|patient id|member id|"
    r"provider id|providernpi|medical record number|mrn|ssn|phone number|email address)"
    r"\s*[:#=]\s*)[^,;|\n]+"
)
PERSON_PATTERN = re.compile(
    r"(?<![\w'-])(?:[A-Z][a-z]{1,}|[A-Z][a-z]+'[A-Z][a-z]+)"
    r"(?:[ -]+(?:[A-Z][a-z]{1,}|[A-Z]\.)){1,3}(?![\w'-])"
)
MONTH = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
DATE = re.compile(
    rf"\b(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}(?:T[\d:.+\-]+Z?)?"
    rf"|\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2,4}}"
    rf"|(?:{MONTH})\.? \d{{1,2}},? \d{{4}}"
    rf"|\d{{1,2}} (?:{MONTH})\.? \d{{4}})\b",
    re.I,
)
BIRTH_DATE = re.compile(r"\b(?:dob|date of birth|birth(?:[ \t]+date)?)\s*:?$", re.I)
SAFE_TITLES = {
    "lumbar mri", "cervical mri", "knee arthroscopy", "cataract surgery",
    "physical therapy", "occupational therapy", "speech therapy", "sleep study",
    "home oxygen", "clinical notes", "fax packet", "requested service",
    "clinical submission", "supporting documents", "requested procedure",
    "synthetic test data", "source record topics", "clinical summary",
    "chart review", "prior authorization", "conservative care", "anterior cruciate",
    "lumbar spine", "progressive motor deficit", "date of service", "demo health plan",
    "new motor deficit", "six weeks", "clinical evidence",
}


def as_date(value: str | date | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        cleaned = value.replace(",", "").replace(".", "/")
        for formatter in ("%Y/%m/%d", "%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y", "%m-%d-%y",
                          "%b %d %Y", "%B %d %Y", "%d %b %Y", "%d %B %Y"):
            try:
                return datetime.strptime(cleaned, formatter).date()
            except ValueError:
                continue
        return None


def mask_calendar_dates(text: str) -> tuple[str, dict[str, str]]:
    """Replace dates with opaque slots before inference. Bind their meaning only via tool arguments."""
    slots = {}

    def replace(match):
        day = as_date(match.group())
        if not day:
            raise ValueError("Invalid calendar date")
        key = f"D{len(slots) + 1}"
        slots[key] = day.isoformat()
        return key

    return DATE.sub(replace, text), slots


def _mask_dates(text: str, reference_date: str | date | None) -> str:
    """Preserve clinical intervals and disclose age only from birth through 89 years."""
    anchor = as_date(reference_date)

    def shift_date(match: re.Match[str]) -> str:
        day = as_date(match.group())
        if day is None or anchor is None:
            return "[date]"
        if BIRTH_DATE.search(text[max(0, match.start() - 28):match.start()].rstrip()):
            age = anchor.year - day.year - ((anchor.month, anchor.day) < (day.month, day.day))
            return f"age {age} years" if 0 <= age <= 89 else "[age redacted]"
        delta = (day - anchor).days
        return f"day {delta:+d}" if delta else "day 0"

    return DATE.sub(shift_date, text)


def _mask_fields(
    text: str,
    identifiers: Iterable[str],
    reference_date: str | date | None,
    name_pattern: re.Pattern[str] | None,
    contacts: tuple[re.Pattern[str], ...],
) -> str:
    """Apply both paths' shared rules before their final person-name checks."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Cf")
    text = _mask_dates(text, reference_date)

    # Known identifiers take precedence even when they resemble a clinical title.
    for value in known_identifiers(tuple(identifiers)):
        text = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", "[redacted]", text, flags=re.I)
    if name_pattern is not None:
        text = name_pattern.sub("[redacted]", text)
    text = LABEL_PATTERN.sub(r"\1[redacted]", text)
    text = INLINE_LABEL_PATTERN.sub(r"\1[redacted]", text)
    for pattern in contacts:
        text = pattern.sub("[redacted]", text)
    return text


def mask_copilot_text(
    text: str, names: tuple[str, ...], identifiers: Iterable[str] = (),
    reference_date: str | date | None = None,
) -> str:
    """Match patient directory names and retain structured privacy controls."""
    from app.libs.ai.model_client import AnalysisUnavailable
    from app.privacy.db_names import mask_names

    masked = mask_names(text, names)
    clean = _mask_fields(masked, identifiers, reference_date, None, STRUCTURED_CONTACTS)
    if len(clean.encode()) > 6000 or "<|" in clean or "\x00" in clean:
        raise AnalysisUnavailable("Invalid Copilot input.")
    return clean


def sanitize_text(
    text: str,
    identifiers: Iterable[str] = (),
    reference_date: str | date | None = None,
    *,
    recognized_titles: Iterable[str] = (),
) -> str:
    """Mask document and display text, preserving recognized clinical titles."""
    text = _mask_fields(text, identifiers, reference_date, corpus_name_pattern(), CONTACT_PATTERNS)

    allowed = SAFE_TITLES | {title.casefold() for title in recognized_titles}
    return PERSON_PATTERN.sub(
        lambda match: match.group() if match.group().casefold() in allowed else "[redacted]", text
    )


def sanitized_value(value: Any, identifiers: Iterable[str], reference_date=None,
                    *, recognized_titles: Iterable[str] = ()) -> Any:
    """Recursively prepare closed-schema values, preserving structural keys."""
    if isinstance(value, str):
        return sanitize_text(value, identifiers, reference_date, recognized_titles=recognized_titles)
    if isinstance(value, list):
        return [sanitized_value(item, identifiers, reference_date, recognized_titles=recognized_titles)
                for item in value]
    if isinstance(value, dict):
        return {key: sanitized_value(item, identifiers, reference_date, recognized_titles=recognized_titles)
                for key, item in value.items()}
    if value is None or isinstance(value, (int, float, bool)):
        return value
    raise TypeError("Unsupported value at the model boundary.")
