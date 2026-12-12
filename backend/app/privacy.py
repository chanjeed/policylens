"""Local identifier controls for the synthetic evaluation corpus."""

import csv
import os
import re
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
IDENTIFIER_KEYS = {
    "caseid", "documentid", "encounterid", "externalid", "member", "memberid",
    "membername", "mrn", "npi", "patient", "patientid", "patientname", "provider",
    "providerid", "providername", "providernpi", "submissionid", "ssn", "email",
    "firstname", "lastname", "fullname", "address", "phone", "fax",
}
CONTACT_PATTERNS = (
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
    re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Doctor)\.?\s+[A-Z][\w'-]+(?:\s+[A-Z][\w'-]+){0,2}\b"),
    re.compile(r"\b(?:CASE-SYN-\d{3}-[A-Z]|(?:PA|FAX)-\d{4,})\b", re.I),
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


def dataset_root() -> Path:
    return Path(os.environ.get("POLICYLENS_DATASET_ROOT", str(ROOT / "dataset")))


def known_identifiers(*values: Any) -> tuple[str, ...]:
    output = set()

    def collect(value: Any, *, direct: bool = False) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                token = re.sub(r"[^a-z]", "", str(key).lower())
                matched = token in IDENTIFIER_KEYS or (direct and token in {"value", "id", "name"})
                collect(item, direct=matched)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                collect(item, direct=direct)
        elif direct and isinstance(value, str) and len(value.strip()) > 2:
            output.add(value.strip())

    for value in values:
        collect(value, direct=isinstance(value, (str, list, tuple, set)))
    return tuple(sorted(output, key=lambda value: (-len(value), value)))


@lru_cache(maxsize=4)
def _corpus_names(root: Path) -> re.Pattern[str] | None:
    names = set()
    location = root / "member_history" / "csv"
    for table in ("patients", "providers", "organizations"):
        path = location / f"{table}.csv"
        if not path.is_file():
            continue
        with path.open(newline="", encoding="utf-8-sig") as source:
            for row in csv.DictReader(source):
                if table == "patients":
                    first = re.sub(r"\d+$", "", row.get("FIRST", ""))
                    last = re.sub(r"\d+$", "", row.get("LAST", ""))
                    name = f"{first} {last}".strip()
                else:
                    name = row.get("NAME", "").strip()
                if len(name) > 4 and set(name.split()) - {"synthetic"}:
                    names.add(name)
    if not names:
        return None
    phrases = sorted(names, key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, phrases)) + r")(?!\w)", re.I)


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


def sanitize_text(
    text: str,
    identifiers: Iterable[str] = (),
    reference_date: str | date | None = None,
    *,
    recognized_titles: Iterable[str] = (),
) -> str:
    """Remove direct identifiers before any input crosses the local model boundary."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(char for char in text if unicodedata.category(char) != "Cf")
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

    text = DATE.sub(shift_date, text)
    for value in known_identifiers(tuple(identifiers)):
        text = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", "[redacted]", text, flags=re.I)
    pattern = _corpus_names(dataset_root())
    if pattern is not None:
        text = pattern.sub("[redacted]", text)
    text = LABEL_PATTERN.sub(r"\1[redacted]", text)
    text = INLINE_LABEL_PATTERN.sub(r"\1[redacted]", text)
    for pattern in CONTACT_PATTERNS:
        text = pattern.sub("[redacted]", text)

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
