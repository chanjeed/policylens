"""Offline OCR comparison. Run from backend with the repository on PYTHONPATH."""

import argparse
from collections import Counter, defaultdict
from datetime import UTC, datetime
from io import BytesIO
import json
from pathlib import Path
from random import Random

from PIL import Image

from app.database.models import Case
from app.services.analysis.intake import extract_intake_fields
from app.services.analysis.review import MIN_FIELD_CONFIDENCE, field_threshold, initial_review
from app.workers.case_analysis import MIN_EXPEDITED_CONFIDENCE, _shorten_deadline
from .run_extraction import DATASET, cohort_samples, comparable


def covers():
    from scripts.prepare_demo import PROVIDER_ID, raster_page

    labels = DATASET / "synthetic_policies/evaluation/labelled_cases.json"
    cases = {c["case_id"]: c for c in json.loads(labels.read_text())}
    for n in range(1, 11):
        case = cases[f"CASE-SYN-{n:03d}-A"]
        expected = {
            "member_id": f"SYN-MEMBER-{n:03d}", "provider_id": PROVIDER_ID,
            "service_date": f"2026-01-{n:02d}", "service_code": case["service_code"],
            "urgency": "expedited" if n % 2 else "standard", "diagnosis_codes": ["M54.50"],
        }
        lines = [
            "PolicyLens synthetic FAX",
            f"Synthetic patient ID: {expected['member_id']}",
            f"Provider ID: {expected['provider_id']}",
            f"Service date: {expected['service_date']}",
            f"Urgency: {expected['urgency']}",
            f"Requested service: {expected['service_code']}",
            "Diagnosis codes: M54.50",
        ]
        page = raster_page("\n".join(lines)).convert("L")
        grain = Image.frombytes("L", page.size, Random(n).randbytes(page.width * page.height))
        for name, image in (
            ("normal", page),
            ("rotation", page.rotate(3, Image.Resampling.BICUBIC, fillcolor=255)),
            ("noise", Image.blend(page, grain, 0.32)),
            ("low_resolution", page.resize((375, 500), Image.Resampling.LANCZOS)),
            ("missing", raster_page("\n".join(lines[:-1])).convert("L")),
        ):
            pdf = BytesIO()
            image.save(pdf, format="PDF", resolution=200 * image.width / page.width)
            yield name, pdf.getvalue(), dict(expected, diagnosis_codes=None) if name == "missing" else expected


def score(samples, extract=extract_intake_fields):
    fields = defaultdict(Counter)
    urgency = Counter()
    errors = Counter()
    count = 0
    for data, expected in samples:
        count += 1
        failed = False
        try:
            values = extract(data, force_ocr=True)
        except (ValueError, RuntimeError, OSError) as exc:
            failed = True
            errors[type(exc).__name__] += 1
            values = {}
        review = initial_review({"missing_fields": list(expected)}, values, [], [], None)
        for key, label in expected.items():
            field = values.get(key) or {}
            value = field.get("value")
            stats = fields[key]
            stats["total"] += 1
            stats["correct"] += not failed and comparable(value) == comparable(label) and (
                label is not None or key in review["missing_fields"]
            )
            if label is None:
                stats["expected_absent"] += 1
            elif value is None:
                stats["undetected"] += 1
            if value is not None and field.get("confidence", 0) < field_threshold(key, value):
                stats["low"] += 1
                stats["flagged"] += "low_confidence_" + key in review["review_flags"]
        if "urgency" in expected:
            actual = (values.get("urgency") or {}).get("value")
            case = Case(urgency="standard", received_at=datetime(2026, 1, 1, tzinfo=UTC))
            _shorten_deadline(case, values)
            if expected["urgency"] == "expedited":
                urgency["expedited"] += 1
                urgency["read_standard"] += actual == "standard"
                urgency["unread"] += actual is None
                urgency["remained_standard"] += case.urgency == "standard"
            else:
                urgency["standard"] += 1
                urgency["read_expedited"] += actual == "expedited"
    for stats in fields.values():
        percent = 100 * stats["correct"] / stats["total"]
        stats["accuracy_pct"] = round(percent, 2)
        stats["gap_pp"] = round(percent - 90, 2)
    return {"packets": count, "errors": errors, "fields": dict(fields), "urgency": urgency}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {"review_below": MIN_FIELD_CONFIDENCE, "expedite_at": MIN_EXPEDITED_CONFIDENCE}
    if args.pilot:
        report["pilot"] = score((p.read_bytes(), labels) for _, p, labels in cohort_samples(DATASET))
    groups = defaultdict(list)
    for name, data, expected in covers():
        groups[name].append((data, expected))
    report["conditions"] = {name: score(samples) for name, samples in groups.items()}
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        with args.output.open("x") as output:
            output.write(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
