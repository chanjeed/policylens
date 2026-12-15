"""Request-local masking of directory names and explicit case intake fields."""

import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Case, Patient


_NAME_FIELDS = (
    "patient_name", "member_name", "provider_name", "full_name", "first_name", "last_name",
    "patientName", "memberName", "providerName", "fullName", "firstName", "lastName",
)


def _normalize(value: str) -> str:
    visible = "".join(char for char in value if unicodedata.category(char) != "Cf")
    return unicodedata.normalize("NFKC", visible)


def load_names(db: Session) -> tuple[str, ...]:
    """Read only name fields. Normal ID-only intake may yield no names."""
    fields = [Case.extracted[key] for key in _NAME_FIELDS]
    fields.extend(Case.extracted[key]["name"] for key in ("patient", "member", "provider"))
    statement = select(*fields).execution_options(autoflush=False, yield_per=256)
    names = set()
    directory = select(Patient.first_name, Patient.last_name).execution_options(autoflush=False)
    for first, last in db.execute(directory):
        # Synthea adds numeric suffixes to names. Match both spellings, but
        # avoid treating every isolated first name as a known identity.
        for given, family in ((first, last), (first.rstrip("0123456789"), last.rstrip("0123456789"))):
            if given and family:
                names.update((f"{given} {family}", f"{family}, {given}"))
    for row in db.execute(statement):
        for field in row:
            value = field.get("value") if isinstance(field, dict) else field
            if isinstance(value, str) and (name := _normalize(value).strip()):
                names.add(name)
    return tuple(sorted(names, key=lambda name: (-len(name), name)))


def _latin(char: str) -> bool:
    return char.isdigit() or "LATIN" in unicodedata.name(char, "")


def mask_names(text: str, names: tuple[str, ...]) -> str:
    """Match literal names, including Japanese names adjacent to particles."""
    if not names or not text:
        return text
    original = text
    text = _normalize(text)
    # Track original spans across spaces and Unicode case-fold expansions.
    offsets = [i for i, char in enumerate(text) if not char.isspace() for _ in char.casefold()]
    folded = "".join(text.casefold().split())
    spans = []
    for name in names:
        token = "".join(_normalize(name).casefold().split())
        if not token:
            continue
        start = 0
        while (index := folded.find(token, start)) >= 0:
            start = index + 1
            left, right = offsets[index], offsets[index + len(token) - 1] + 1
            if left and _latin(text[left]) and _latin(text[left - 1]):
                continue
            if right < len(text) and _latin(text[right - 1]) and _latin(text[right]):
                continue
            spans.append((left, right))

    if not spans:
        return original
    output = []
    end = 0
    for left, right in sorted(spans):
        if left >= end:
            output.extend((text[end:left], "[redacted]"))
        end = max(end, right)
    return "".join(output) + text[end:]
