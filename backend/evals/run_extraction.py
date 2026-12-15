"""Measure OCR field extraction with labeled synthetic fax cover pages."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable
from contextlib import ExitStack
import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from .run_quality import Score, nearest_rank_p95


ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "dataset"
VARIANTS = ("A", "B", "E")
INTAKE_FIELDS = {
    "member_id", "provider_id", "service_code", "diagnosis_codes", "service_date", "urgency",
}
Sample = tuple[str, Path, dict]


def read_manifest(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def portable_samples(root: Path, variants: Iterable[str]) -> list[Sample]:
    samples = []
    for variant in variants:
        directory = (root / variant).resolve()
        for row in read_manifest(directory / "ocr-manifest.jsonl"):
            path = (directory / row["filename"]).resolve()
            if not path.is_relative_to(directory) or not INTAKE_FIELDS <= row["expected"].keys():
                raise ValueError("A generated OCR fixture is missing required labels or has an invalid path")
            samples.append((variant, path, row["expected"]))
    return samples


def cohort_samples(dataset: Path, *, holdout: bool = False) -> list[Sample]:
    pilot = dataset / "fax_packets" / "pilot"
    packets = pilot.parent / "packets" if holdout else pilot
    rows = read_manifest(packets / "manifest.jsonl")
    if holdout:
        pilot_rows = read_manifest(pilot / "manifest.jsonl")
        keys = ("packet_id", "synthea_patient_id", "encounter_id", "source_note_id")
        excluded = {key: {item[key] for item in pilot_rows} for key in keys}
        rows = [row for row in rows if all(row[key] not in excluded[key] for key in keys)]
    encounters = dataset / "member_history" / "csv" / "encounters.csv"
    with encounters.open(encoding="utf-8-sig", newline="") as source:
        cover_dates = {row["Id"]: row["START"][:10] for row in csv.DictReader(source)}

    return [
        (
            fixture["packet_id"],
            packets / f"{fixture['packet_id']}.pdf",
            {
                "member_id": fixture["synthea_patient_id"],
                "service_date": cover_dates[fixture["encounter_id"]],
                "specialty": fixture["specialty"],
            },
        )
        for fixture in rows
    ]


def comparable(value):
    if isinstance(value, str):
        return " ".join(value.casefold().split())
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return sorted(map(comparable, value))
    return value


def measure_extraction(
    samples: list[Sample], extract: Callable[..., dict],
    *, unavailable: tuple[type[Exception], ...] = (),
) -> dict:
    scores: dict[str, Score] = {}
    overall = Score()
    elapsed = []
    errors = []
    for packet_id, path, expected in samples:
        data = path.read_bytes()
        started = perf_counter()
        try:
            fields = extract(data, force_ocr=True)
        except (RuntimeError, ValueError, OSError, *unavailable) as error:
            errors.append({"packet_id": packet_id, "error_type": type(error).__name__})
            fields = {}
        else:
            elapsed.append(perf_counter() - started)
        for field, label in expected.items():
            value = (fields.get(field) or {}).get("value")
            correct = value is not None and comparable(value) == comparable(label)
            scores.setdefault(field, Score()).add(correct)
            overall.add(correct)

    expected_fields = {field for _, _, values in samples for field in values}
    return {
        "source": "labelled synthetic OCR covers",
        "packets_attempted": len(samples),
        "packets_evaluated": len(samples) - len(errors),
        "fields": {field: score.report() for field, score in sorted(scores.items())},
        "unlabelled_fields": sorted((INTAKE_FIELDS | {"supporting_findings"}) - expected_fields),
        "overall": overall.report(),
        "packet_p95_seconds": nearest_rank_p95(elapsed),
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--cohort-pilot", action="store_true")
    source.add_argument("--cohort-holdout", action="store_true", help="Exclude pilot packets, patients, encounters and notes")
    source.add_argument("--fixtures", type=Path, help="Existing portable fixture root with A, B and E subdirectories")
    parser.add_argument("--dataset", type=Path, default=DATASET, help="Local cohort root for --cohort-pilot")
    parser.add_argument("--limit", type=int, help="Smaller run for local troubleshooting")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    from app.services.analysis.intake import extract_intake_fields
    from app.libs.ai.model_client import AnalysisUnavailable

    with ExitStack() as stack:
        if args.cohort_pilot or args.cohort_holdout:
            cohort = cohort_samples(args.dataset, holdout=args.cohort_holdout)
            expected_count = len(cohort) if args.cohort_holdout else 10
            samples = cohort[:args.limit]
        else:
            expected_count = len(VARIANTS)
            variants = VARIANTS[:args.limit]
            fixture_root = args.fixtures
            if fixture_root is None:
                fixture_root = Path(stack.enter_context(TemporaryDirectory(prefix="policylens-ocr-eval-")))
                for variant in variants:
                    subprocess.run(
                        [sys.executable, str(ROOT / "scripts" / "prepare_demo.py"),
                         "--output", str(fixture_root / variant), "--variant", variant],
                        timeout=45, check=True, capture_output=True,
                    )
            samples = portable_samples(fixture_root, variants)
        report = measure_extraction(samples, extract_intake_fields, unavailable=(AnalysisUnavailable,))

    if args.cohort_holdout:
        report["source"] = "synthetic OCR covers excluding pilot overlap"
        report["eligible_packets"] = expected_count
    encoded = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    passed = (
        report["packets_attempted"] == expected_count > 0
        and not report["errors"]
        and (report["overall"]["rate"] or 0) >= 0.90
    )
    return int(args.enforce and not passed)


if __name__ == "__main__":
    raise SystemExit(main())
