"""Add history-only examples from the synthetic PA manifest after patient_seed."""

import argparse
from datetime import datetime
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.models import Case, HistoricalDecision, Patient, now
from app.database.session import SessionLocal
from app.services.audit import audit


# Original request -> expected prior service and outcome pairs, excluding future decisions.
EXAMPLES = {
    "PA-00399": [("SYN-SVC-001", "approved")],
    "PA-00421": [],
    "PA-00422": [("SYN-SVC-001", "denied")],
    "PA-00435": [("SYN-SVC-010", "partial")],
    "PA-00498": [("SYN-SVC-004", "approved"), ("SYN-SVC-014", "approved")],
}


def seed_patient_demo(db: Session, root: Path) -> int:
    """Stage five reviewer examples without submitting documents or scheduling analysis."""
    requests = {}
    with (root / "pa_requests/generated/manifest.jsonl").open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            key = row["case_id"]
            if key in EXAMPLES and not row["duplicate_of"]:
                if key in requests:
                    raise ValueError("Multiple original requests for the same demo case.")
                requests[key] = row
    if requests.keys() != EXAMPLES.keys():
        raise ValueError("The synthetic PA manifest is missing demo cases.")

    added = 0
    for key, expected in EXAMPLES.items():
        case_id = str(uuid5(NAMESPACE_URL, f"policylens/patient-demo/{key}"))
        row = requests[key]
        member = row["member_id"]
        reference = f"PA-99{key[-3:]}"
        existing = db.get(Case, case_id)
        if existing is not None:
            if (existing.provider_id, existing.external_id, existing.member_id) != ("patient-demo", reference, member):
                raise ValueError("Conflicting demo case. Verify the manifest and existing case before retrying.")
            continue
        try:
            received = datetime.fromisoformat(row["first_received_at"])
            deadline = datetime.fromisoformat(row["due_at"])
        except ValueError:
            raise ValueError("Invalid demo case timestamp.") from None
        if not received.tzinfo or not deadline.tzinfo or deadline <= received:
            raise ValueError("Invalid demo case dates.")
        if received > now():
            raise ValueError("The demo case receipt is in the future.")
        prior = db.execute(select(HistoricalDecision.service_code, HistoricalDecision.decision).where(
            HistoricalDecision.patient_id == member, HistoricalDecision.decision_date < received,
        ))
        if db.get(Patient, member) is None or sorted(prior) != expected:
            raise ValueError("Unexpected demo history. Run patient_seed with the matching dataset first.")

        # Keep these examples out of both provider accounts and their duplicate matching.
        case = Case(
            id=case_id, provider_id="patient-demo", external_id=reference,
            member_id=member, service_code=row["service_code"], plan_id=row["plan_id"],
            policy_id=row["policy_id"], urgency=row["urgency"], received_at=received,
            deadline_at=deadline, status="needs_review", missing_fields=["attachments"],
            extracted={
                field: {"value": row[field], "confidence": 1.0, "source": row["channel"]}
                for field in ("member_id", "encounter_id", "provider_npi", "service_code",
                              "service_date", "diagnosis_codes", "urgency")
            },
        )
        db.add(case)
        db.flush()
        audit(db, actor_id="patient-demo", actor_role="system", action="patient_demo_seed",
              case_id=case.id, outcome="history_only")
        added += 1
    return added


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Synthetic dataset directory")
    args = parser.parse_args()
    try:
        with SessionLocal.begin() as session:
            count = seed_patient_demo(session, args.root)
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        parser.error("Cannot read the synthetic PA manifest. Check the file and its schema.")
    except ValueError as exc:
        parser.error(str(exc))
    except SQLAlchemyError:
        parser.error("Cannot import demo cases. Check the database and current migration.")
    print(f"Added {count} history-only demo cases. Search PA-99 as Nurse or Physician.")
