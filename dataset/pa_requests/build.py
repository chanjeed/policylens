"""Build a local synthetic PA intake corpus from the PolicyLens datasets."""

import argparse
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import random
import re
from tempfile import TemporaryDirectory

from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from fhir import make_bundle, verify_bundle


ROOT = Path(__file__).resolve().parent
DATASET = ROOT.parent
SYNTHETIC_POLICIES = DATASET / "synthetic_policies"
FAX_PACKETS = DATASET / "fax_packets" / "packets"
SOURCES = DATASET / "member_history" / "csv"
START = datetime(2026, 12, 12, tzinfo=timezone.utc)
DIAGNOSES = {
    1: ("M54.50", "M54.16"), 2: ("H25.9",), 3: ("M17.9", "M17.11", "M17.12"),
    4: ("M54.16", "M54.17"), 5: ("G24.3", "G81.10"), 6: ("G47.33",),
    7: ("J44.9", "R09.02"), 8: ("Z99.3", "G82.20"), 9: ("L89.152", "L97.919"),
    10: ("M25.561", "M54.50", "M25.511"), 11: ("M25.511", "M25.512", "M25.519"),
    12: ("M43.16", "M48.061"), 13: ("M25.361", "M25.362"), 14: ("R06.83", "R06.81"),
    15: ("E11.9", "E10.9"), 16: ("R27.9", "M62.81", "M25.641"),
    17: ("R47.01", "R47.1"), 18: ("J45.909", "J44.9"), 19: ("I89.0", "I87.2"),
    20: ("H54.7", "H54.8"),
}
# A fax can be reused as intake evidence only on the same patient and encounter,
# with a directly related service scenario. The fax supplies no decision label.
FAX_SERVICES = {
    "239873007": (3, "M17.9"),       # Knee osteoarthritis
    "307731004": (11, "M25.519"),    # Rotator cuff tendon injury
    "195967001": (18, "J45.909"),    # Asthma
    "233678006": (18, "J45.909"),    # Childhood asthma
}
CHANNELS = ("portal", "fhir")
OUTPUT_NAMES = {
    "portal": "portal_requests.jsonl",
    "fhir": "fhir_bundles.jsonl",
    "manifest": "manifest.jsonl",
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def json_lines(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def timestamp(value):
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def synthetic_npi(index):
    # The leading 9 avoids the assigned NPI prefixes 1 and 2. Preserve the
    # standard check digit so format and checksum handling can still be tested.
    prefix = f"9{index:08d}"
    padded = "80840" + prefix
    digits = [int(char) * (2 if n % 2 == 0 else 1)
              for n, char in enumerate(reversed(padded))]
    checksum = (-sum(digit // 10 + digit % 10 for digit in digits)) % 10
    return prefix + str(checksum)


def load_sources(fax_packets=FAX_PACKETS):
    metadata = read_json(SYNTHETIC_POLICIES / "policy_manifest.json")
    by_policy_id = {item["policy_id"]: item for item in metadata}
    policies = {}
    for item in read_json(SYNTHETIC_POLICIES / "policies.json"):
        number = item["number"]
        policy = by_policy_id[f"SYN-{number:03d}"]
        path = SYNTHETIC_POLICIES / policy["path"]
        if not path.is_file() or not policy["service_codes"]:
            raise ValueError(f"Missing policy PDF or service code: {policy['policy_id']}")
        policies[number] = {
            "title": item["title"], "effective_date": policy["effective_date"],
            "policy_id": policy["policy_id"], "plan_id": policy["plan_id"],
            "service_code": policy["service_codes"][0],
        }
    if set(policies) != set(DIAGNOSES):
        raise ValueError("Synthetic policy manifest and diagnosis fixtures differ")

    patients = {
        row["Id"] for row in csv_rows(SOURCES / "patients.csv")
        if not row["DEATHDATE"] or date.fromisoformat(row["DEATHDATE"]) >= START.date()
    }
    provider_ids = sorted({row["Id"] for row in csv_rows(SOURCES / "providers.csv")})
    npis = {provider_id: synthetic_npi(index) for index, provider_id in enumerate(provider_ids, 1)}
    encounters = {
        row["Id"]: row for row in csv_rows(SOURCES / "encounters.csv")
        if row["PATIENT"] in patients and row["PROVIDER"] in npis
    }
    if not encounters:
        raise ValueError("No Synthea encounters resolve to eligible synthetic patients and providers")

    faxes = []
    for row in json_lines(fax_packets / "manifest.jsonl"):
        visit = encounters.get(row["encounter_id"])
        service = FAX_SERVICES.get(row["encounter_reason_code"])
        if (not visit or visit["PATIENT"] != row["synthea_patient_id"]
                or (visit["REASONCODE"] or None) != row["encounter_reason_code"]):
            raise ValueError(f"Fax source mismatch: {row['packet_id']}")
        if not service:
            continue
        packet_id = row["packet_id"]
        if not re.fullmatch(r"FAX-\d{4,}", packet_id):
            raise ValueError("Invalid fax packet ID")
        pdf = fax_packets / f"{packet_id}.pdf"
        if not pdf.is_file():
            raise ValueError(f"Missing fax PDF: {packet_id}")
        faxes.append((row, service, pdf))
    return policies, encounters, npis, faxes


def scenario_indices(rng, case_count, fax_count):
    # Spread missing payloads across the corpus, while keeping fax joins complete.
    per_type = case_count // 38
    omitted = rng.sample(range(fax_count, case_count), 2 * per_type)
    return dict.fromkeys(omitted[:per_type], "missing_attachment") | dict.fromkeys(
        omitted[per_type:], "missing_diagnosis",
    )


def generate(count, seed, output, fax_packets=FAX_PACKETS):
    policies, encounters, npis, faxes = load_sources(fax_packets)
    rng = random.Random(seed)
    retry_count = count // 20
    # Round the retries down to an even count so equal-sized channel streams
    # remain possible with alternating original submissions.
    retry_count -= retry_count % 2
    case_count = count - retry_count
    faxes = faxes[:min(len(faxes), case_count // 4)]
    missing = scenario_indices(rng, case_count, len(faxes))
    fax_visits = [row["encounter_id"] for row, _, _ in faxes]
    source_ids = sorted(set(encounters) - set(fax_visits))
    if not source_ids and case_count > len(fax_visits):
        raise ValueError("No non-fax encounters remain for synthetic fixtures")
    covered_members = {encounters[visit]["PATIENT"] for visit in fax_visits}
    first_visits, other_visits = [], []
    for visit in rng.sample(source_ids, len(source_ids)):
        member = encounters[visit]["PATIENT"]
        if member in covered_members:
            other_visits.append(visit)
        else:
            first_visits.append(visit)
            covered_members.add(member)
    # Give each member a first case before sampling additional encounters.
    case_visits = fax_visits + (first_visits + other_visits)[:case_count - len(fax_visits)]
    while len(case_visits) < case_count:
        size = min(case_count - len(case_visits), len(source_ids))
        case_visits.extend(rng.sample(source_ids, size))
    cases = []
    events = []
    for index, initial_visit_id in enumerate(case_visits):
        number = index % len(policies) + 1
        diagnoses = [rng.choice(DIAGNOSES[number])]
        case_id = f"PA-{index + 1:05d}"
        cohort = missing.get(index, "complete")
        fax_id = None
        visit_id = initial_visit_id
        if index < len(faxes):
            fax, (number, code), pdf = faxes[index]
            diagnoses = [code]
            attachment = os.path.relpath(pdf, output).replace(os.sep, "/")
            fax_id = fax["packet_id"]
        else:
            attachment = f"attachments/{case_id}.pdf"
        if cohort == "missing_diagnosis":
            diagnoses = []
        visit = encounters[visit_id]
        policy = policies[number]
        provider = visit["PROVIDER"]
        urgency = "expedited" if index % 9 == 0 else "standard"
        received = START + timedelta(minutes=index * 8)
        due = received + timedelta(hours=72 if urgency == "expedited" else 168)
        if date.fromisoformat(policy["effective_date"]) > received.date():
            raise ValueError(f"Policy starts after the fixture intake date: {policy['policy_id']}")
        case = {
            "case_id": case_id, "member_id": visit["PATIENT"], "encounter_id": visit_id,
            "encounter_class": visit["ENCOUNTERCLASS"], "source_provider_id": provider,
            "provider_npi": npis[provider], "service_code": policy["service_code"],
            "service_name": policy["title"], "diagnosis_codes": diagnoses, "urgency": urgency,
            "service_date": (received.date() + timedelta(days=rng.randint(9, 28))).isoformat(),
            "first_received_at": timestamp(received), "due_at": timestamp(due),
            "policy_id": policy["policy_id"], "plan_id": policy["plan_id"],
            "attachments": [] if cohort == "missing_attachment" else [attachment],
            "fax_packet_id": fax_id, "scenario": cohort,
            "status": "received" if cohort == "complete" else "pended_info",
        }
        cases.append(case)
        events.append((received, CHANNELS[index % 2], index, False))

    for channel in range(2):
        eligible = [
            index for index in range(channel, case_count, 2)
            if cases[index]["scenario"] == "complete"
        ]
        for index in rng.sample(eligible, retry_count // 2):
            received = events[index][0] + timedelta(minutes=rng.randint(15, 720))
            events.append((received, CHANNELS[1 - channel], index, True))

    first_submission = {}
    submissions = []
    for sequence, (received, channel, index, duplicate) in enumerate(sorted(events), 1):
        case = cases[index]
        submission = f"PA-SUB-{sequence:05d}"
        original = first_submission.setdefault(index, submission)
        submissions.append({
            **case, "submission_id": submission, "channel": channel,
            "received_at": timestamp(received), "duplicate_of": original if duplicate else None,
        })
    return cases, submissions


def write_note(path, case):
    canvas = Canvas(str(path), pagesize=(612, 792), pageCompression=1, invariant=1)
    canvas.setTitle(f"Clinical intake note {case['case_id']}")
    canvas.setFont("Helvetica-Bold", 16)
    canvas.drawString(54, 728, "PolicyLens synthetic clinical intake note")
    canvas.setFont("Helvetica", 11)
    text = canvas.beginText(54, 686)
    text.setLeading(21)
    diagnoses = ", ".join(case["diagnosis_codes"]) or "Pending from requesting provider"
    for line in (
        "Fictional data for intake testing",
        f"Case: {case['case_id']}",
        f"Member: {case['member_id']}",
        f"Encounter: {case['encounter_id']}",
        f"Requested service: {case['service_name']}",
        f"Requested service date: {case['service_date']}",
        f"Indication codes (ICD-10-CM): {diagnoses}",
        f"Review priority: {case['urgency']}",
        f"Reference policy: {case['policy_id']}",
        "",
        "The requesting provider asks for review of the service above.",
        "Additional clinical evidence may be requested during review.",
    ):
        text.textLine(line)
    canvas.drawText(text)
    canvas.save()


def portal_payload(row):
    fields = (
        "submission_id", "case_id", "member_id", "encounter_id", "provider_npi",
        "service_code", "service_date", "diagnosis_codes", "urgency", "channel",
        "received_at", "attachments", "policy_id", "plan_id",
    )
    return {field: row[field] for field in fields}


def encode(row):
    return json.dumps(row, separators=(",", ":"), ensure_ascii=True) + "\n"


def verify_files(directory, output, cases, submissions):
    actual = list(json_lines(directory / OUTPUT_NAMES["manifest"]))
    if actual != submissions:
        raise ValueError("Manifest does not match the expected intake records")
    count_by_channel = Counter(row["channel"] for row in actual)
    streams = {
        channel: iter(json_lines(directory / OUTPUT_NAMES[channel])) for channel in CHANNELS
    }
    seen_originals = {}
    for row in actual:
        submission, case_id = row["submission_id"], row["case_id"]
        original = seen_originals.setdefault(case_id, row)
        if row is not original:
            if (row["duplicate_of"] != original["submission_id"]
                    or row["channel"] == original["channel"]
                    or row["due_at"] != original["due_at"]
                    or row["received_at"] <= original["received_at"]):
                raise ValueError(f"Invalid cross-channel retry: {submission}")
        else:
            received = datetime.fromisoformat(row["received_at"].replace("Z", "+00:00"))
            due = datetime.fromisoformat(row["due_at"].replace("Z", "+00:00"))
            if row["duplicate_of"] is not None or due - received != timedelta(
                    hours=72 if row["urgency"] == "expedited" else 168):
                raise ValueError(f"Invalid initial deadline: {submission}")
        payload = next(streams[row["channel"]], None)
        if payload is None:
            raise ValueError(f"Missing payload: {submission}")
        if row["channel"] == "portal":
            if payload != portal_payload(row):
                raise ValueError(f"Portal payload differs from manifest: {submission}")
        else:
            verify_bundle(payload, row, submission, row["received_at"])
    if any(next(stream, None) is not None for stream in streams.values()):
        raise ValueError("Unexpected extra payloads")
    if len(seen_originals) != len(cases):
        raise ValueError("Case count does not match the manifest")
    expected_notes = set()
    checked_faxes = set()
    for case in cases:
        expected_status = "received" if case["diagnosis_codes"] and case["attachments"] else "pended_info"
        if case["status"] != expected_status:
            raise ValueError(f"Invalid missing-information status: {case['case_id']}")
        for attachment in case["attachments"]:
            if case["fax_packet_id"]:
                pdf_path = (output / attachment).resolve()
                if pdf_path not in checked_faxes:
                    with pdf_path.open("rb") as stream:
                        if len(PdfReader(stream).pages) != 2:
                            raise ValueError(f"Invalid reused fax: {case['fax_packet_id']}")
                    checked_faxes.add(pdf_path)
            else:
                pdf_path = directory / attachment
                expected_notes.add(pdf_path)
                with pdf_path.open("rb") as stream:
                    pages = PdfReader(stream).pages
                    if len(pages) != 1 or case["case_id"] not in pages[0].extract_text():
                        raise ValueError(f"Invalid clinical note: {case['case_id']}")
    if set((directory / "attachments").glob("*.pdf")) != expected_notes:
        raise ValueError("Clinical note files do not match the manifest")
    return count_by_channel


def build(output, cases, submissions):
    with TemporaryDirectory(prefix=".pa-requests-", dir=output.parent) as temp:
        staging = Path(temp)
        notes = staging / "attachments"
        notes.mkdir()
        for case in cases:
            if case["attachments"] and not case["fax_packet_id"]:
                write_note(staging / case["attachments"][0], case)
        for channel in CHANNELS:
            with (staging / OUTPUT_NAMES[channel]).open("w", encoding="utf-8") as stream:
                for row in submissions:
                    if row["channel"] == channel:
                        payload = (
                            portal_payload(row) if channel == "portal"
                            else make_bundle(row, row["submission_id"], row["received_at"])
                        )
                        stream.write(encode(payload))
        with (staging / OUTPUT_NAMES["manifest"]).open("w", encoding="utf-8") as stream:
            stream.writelines(encode(row) for row in submissions)
        counts = verify_files(staging, output, cases, submissions)
        output.mkdir()
        # A rename publishes the validated directory in one operation. mkdir
        # reserved the target exclusively, so an existing output is preserved.
        try:
            staging.rename(output)
        except OSError:
            output.rmdir()
            raise
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fax-packets", type=Path, default=FAX_PACKETS)
    parser.add_argument("--count", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")
    requested_output = args.output.absolute()
    output = requested_output.parent.resolve() / requested_output.name
    try:
        if not args.verify and (output.exists() or output.is_symlink()):
            raise ValueError(f"Output already exists: {output}")
        cases, submissions = generate(args.count, args.seed, output, args.fax_packets.resolve())
        if args.verify:
            counts = verify_files(output, output, cases, submissions)
        else:
            counts = build(output, cases, submissions)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"PA requests: {error}\n")
    states = Counter(case["scenario"] for case in cases)
    faxes = sum(case["fax_packet_id"] is not None for case in cases)
    print(f"Verified {len(submissions)} submissions for {len(cases)} unique cases in {output}")
    print(f"Portal: {counts['portal']}; FHIR: {counts['fhir']}; retries: {len(submissions) - len(cases)}")
    print(f"Case scenarios: {dict(sorted(states.items()))}; linked fax packets: {faxes}")


if __name__ == "__main__":
    main()
