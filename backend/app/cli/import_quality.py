"""Import an evaluation report atomically. Never persist source text or traces."""

import argparse
from datetime import datetime
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import QualityRun
from app.database.session import SessionLocal
from app.services.feedback_fixtures import approved_labels
from evals.compare_quality import compare_runs, summarize


class ImportConflict(ValueError):
    """Safe, non-sensitive error message for the operator."""


def import_report(db: Session, report: dict, baseline_id: str | None = None) -> int:
    runs = report.get("runs") if isinstance(report, dict) else None
    feedback = isinstance(runs, list) and any(
        isinstance(run, dict) and run.get("dataset") == "feedback" for run in runs
    )
    summaries = summarize(report, approved_labels=approved_labels(db) if feedback else None)
    baseline = db.get(QualityRun, baseline_id) if baseline_id else None
    if baseline_id:
        if baseline is None:
            raise ImportConflict("Baseline not found. Import the baseline report first.")
        previous = baseline.summary
        if previous["error_count"] or not previous["complete"]:
            raise ImportConflict("Choose a complete baseline without runtime errors.")

    additions = []
    seen = set()
    for summary in summaries:
        run_id = summary["run_id"]
        if run_id in seen or run_id == baseline_id:
            raise ImportConflict("Each run must have a distinct ID, including the baseline.")
        seen.add(run_id)
        existing = db.get(QualityRun, run_id)
        if existing:
            if existing.summary != summary or existing.baseline_id != baseline_id:
                raise ImportConflict("Run already exists with different results or baseline. Use a new run ID.")
            continue
        additions.append(QualityRun(
            run_id=run_id, evaluated_at=datetime.fromisoformat(summary["evaluated_at"]),
            summary=summary, baseline_id=baseline_id,
            comparison=compare_runs(baseline.summary, summary) if baseline else None,
        ))
    db.add_all(additions)
    db.flush()
    return len(additions)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Local JSON from evals.run_quality")
    parser.add_argument("--baseline-id", type=UUID, help="Previously imported, complete run UUID")
    args = parser.parse_args()
    try:
        report = json.loads(args.input.read_text(encoding="utf-8"))
        with SessionLocal.begin() as db:
            added = import_report(db, report, str(args.baseline_id) if args.baseline_id else None)
    except ImportConflict as error:
        parser.error(str(error))
    except OSError:
        parser.error("Cannot read the report. Check the path and file permissions.")
    except ValueError:
        parser.error("Invalid evaluation report. Use complete JSON from the current evals.run_quality.")
    except IntegrityError:
        parser.error("Concurrent import conflict. Check the saved IDs and retry.")
    print(f"Added {added} quality runs.")


if __name__ == "__main__":
    main()
