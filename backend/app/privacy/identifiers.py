"""Identify direct identifiers in structured values and the local corpus."""

import csv
import os
import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.paths import ROOT

IDENTIFIER_KEYS = {
    "caseid", "documentid", "encounterid", "externalid", "member", "memberid",
    "membername", "mrn", "npi", "patient", "patientid", "patientname", "provider",
    "providerid", "providername", "providernpi", "submissionid", "ssn", "email",
    "firstname", "lastname", "fullname", "address", "phone", "fax",
}


def dataset_root() -> Path:
    return Path(os.environ.get("POLICYLENS_DATASET_ROOT", str(ROOT / "dataset")))


def known_identifiers(*values: Any, include_names: bool = True) -> tuple[str, ...]:
    """Mask longer identifiers first so a partial match cannot expose the suffix."""
    output = set()

    def collect(value: Any, *, direct: bool = False) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                token = re.sub(r"[^a-z]", "", str(key).lower())
                if not include_names and token.endswith("name"):
                    continue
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


def corpus_name_pattern() -> re.Pattern[str] | None:
    """Use the synthetic directory for document and presenter masking."""
    return _corpus_names(dataset_root())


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
