"""Import the synthetic patient directory and decision history in one transaction."""

import argparse
import csv
from collections.abc import Callable
from datetime import date, datetime
from itertools import batched
from pathlib import Path

from sqlalchemy import Table, insert, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.time import utc
from app.database.models import HistoricalDecision, Patient
from app.database.session import SessionLocal
from app.services.policies.search import demo_titles


PATIENT_COUNT = 2_000
DECISION_COUNT = 20_000
SERVICES = {f"SYN-SVC-{i:03}": title for i, title in enumerate(demo_titles(), 1)}


def _patient(row: dict[str, str]) -> dict:
    return {
        "id": row["Id"], "first_name": row["FIRST"], "last_name": row["LAST"],
        "birth_date": date.fromisoformat(row["BIRTHDATE"]), "gender": row["GENDER"],
    }


def _decision(row: dict[str, str]) -> dict:
    instant = datetime.fromisoformat(row["decided_at"])
    if instant.tzinfo is None or row["final_decision"] not in {"approved", "denied", "partial"}:
        raise ValueError
    return {
        "id": row["case_id"], "patient_id": row["member_id"],
        "service_code": row["service_code"], "service_name": SERVICES[row["service_code"]],
        "decision": row["final_decision"], "reason": row["denial_reason"].strip() or row["reason"],
        "decision_date": utc(instant),
    }


def _read(path: Path, parse: Callable[[dict[str, str]], dict], expected: int) -> dict[str, dict]:
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)):
            raise ValueError(f"Duplicate column in {path.name}")
        for source in reader:
            try:
                if None in source or None in source.values():
                    raise ValueError
                row = parse(source)
                if any(isinstance(v, str) and not v.strip() for v in row.values()):
                    raise ValueError
            except (KeyError, ValueError, OverflowError):
                # CSV values can contain private identifiers. Report locations only.
                raise ValueError(f"Invalid {path.name} record at line {reader.line_num}") from None
            if row["id"] in rows:
                raise ValueError(f"Duplicate ID in {path.name} at line {reader.line_num}")
            rows[row["id"]] = row
    if len(rows) != expected:
        raise ValueError(f"Expected {expected} records in {path.name}, found {len(rows)}")
    return rows


def _insert_missing(db: Session, table: Table, rows: dict[str, dict]) -> int:
    added = 0
    for ids in batched(rows, 500):
        pending = {key: rows[key] for key in ids}
        for record in db.execute(select(table).where(table.c.id.in_(ids))).mappings():
            existing = dict(record)
            if "decision_date" in existing:
                existing["decision_date"] = utc(existing["decision_date"])
            if pending.pop(existing["id"]) != existing:
                raise ValueError(f"Conflicting record in {table.name}")
        if pending:
            db.execute(insert(table), list(pending.values()))
            added += len(pending)
    return added


def seed_patients(db: Session, root: Path) -> tuple[int, int]:
    """Validate both files and add missing rows in the caller's transaction."""
    patients = _read(root / "member_history/csv/patients.csv", _patient, PATIENT_COUNT)
    decisions = _read(root / "historical_decisions/historical_decisions.csv", _decision, DECISION_COUNT)
    if any(row["patient_id"] not in patients for row in decisions.values()):
        raise ValueError("Historical decision references a patient missing from patients.csv")
    added = _insert_missing(db, Patient.__table__, patients)
    return added, _insert_missing(db, HistoricalDecision.__table__, decisions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Synthetic dataset directory")
    args = parser.parse_args()
    try:
        with SessionLocal.begin() as session:
            patients, decisions = seed_patients(session, args.root)
    except (OSError, UnicodeError, csv.Error):
        parser.error("Cannot read the dataset. Check both CSV files, permissions and UTF-8 encoding.")
    except ValueError as exc:
        parser.error(str(exc))
    except SQLAlchemyError:
        parser.error("Database import failed. Check database connectivity and the current migration.")
    print(f"Added {patients} patients and {decisions} historical decisions.")
