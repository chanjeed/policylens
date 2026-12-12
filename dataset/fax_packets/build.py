"""Generate reproducible image-only fax packets from public source data."""

import argparse
from collections import Counter, defaultdict, deque
import csv
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import random
import re
from time import gmtime
from uuid import UUID

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parent
FONTS = Path("/System/Library/Fonts/Supplemental")
SIZE = (1530, 1980)
DPI = 180
PDF_TIMESTAMP = gmtime(946684800)
SPECIALTIES = {
    "cardiology": (
        "Cardiovascular / Pulmonary",
        ("CARDIOVASCULAR DISEASE (CARDIOLOGY)", "CARDIOVASCULAR DISEASE", "CARDIOLOGY"),
    ),
    "emergency medicine": ("Emergency Room Reports", ("EMERGENCY MEDICINE",)),
    "ear nose and throat": ("ENT - Otolaryngology", ("OTOLARYNGOLOGY",)),
    "gastroenterology": ("Gastroenterology", ("GASTROENTEROLOGY",)),
    "general medicine": (
        "General Medicine", ("GENERAL PRACTICE", "FAMILY PRACTICE", "INTERNAL MEDICINE"),
    ),
    "general surgery": ("Surgery", ("GENERAL SURGERY",)),
    "nephrology": ("Nephrology", ("NEPHROLOGY",)),
    "neurology": ("Neurology", ("NEUROLOGY",)),
    "obstetrics and gynecology": ("Obstetrics / Gynecology", ("OBSTETRICS/GYNECOLOGY",)),
    "ophthalmology": ("Ophthalmology", ("OPHTHALMOLOGY",)),
    "orthopedics": ("Orthopedic", ("ORTHOPEDIC SURGERY",)),
    "radiology": ("Radiology", ("DIAGNOSTIC RADIOLOGY", "RADIOLOGY")),
    "urology": ("Urology", ("UROLOGY",)),
}
# Public sample exports may record the treating clinician as a generalist.
# These codes identify a clinical routing specialty, not a provider specialty.
ROUTING_BY_REASON = {
    "22298006": "cardiology",  # Myocardial infarction
    "88805009": "cardiology",  # Congestive heart failure
    "74400008": "general surgery",  # Appendicitis
    "124171000119105": "neurology",  # Migraine
    "128613002": "neurology",  # Seizure
    "16114001": "orthopedics",  # Ankle fracture
    "239873007": "orthopedics",  # Osteoarthritis of knee
    "263102004": "orthopedics",  # Wrist fracture
    "307731004": "orthopedics",  # Rotator cuff syndrome
    "126906006": "urology",  # Neoplasm of prostate
}
# Only these reviewed terms can cross from free text to the synthetic note.
# Labels describe source mentions without asserting diagnosis or polarity.
TOPICS = {
    "Symptoms and history": (
        "abdominal pain", "back pain", "chest pain", "cough", "diarrhea",
        "difficulty swallowing", "dizziness", "dyspnea", "fatigue", "fever",
        "headache", "heartburn", "hematuria", "joint pain", "knee pain",
        "nausea", "neck pain", "numbness", "shortness of breath", "shoulder pain",
        "swelling", "vomiting", "weakness",
    ),
    "Clinical conditions": (
        "anemia", "arrhythmia", "arthritis", "asthma", "atrial fibrillation",
        "benign prostatic hyperplasia", "colitis", "coronary artery disease",
        "diabetes", "diverticulosis", "fracture", "gastroesophageal reflux",
        "heart failure", "hyperlipidemia", "hypertension", "infection",
        "kidney stone", "migraine", "osteoarthritis", "pneumonia", "reflux",
        "renal failure", "seizure", "stenosis", "stroke",
    ),
    "Examination and care": (
        "blood pressure", "chest x-ray", "colonoscopy", "contrast",
        "ct scan", "echocardiogram", "electrocardiogram", "endoscopy",
        "follow-up", "heart rate", "laboratory tests", "mri", "physical therapy",
        "range of motion", "stress test", "ultrasound", "urinalysis", "x-ray",
    ),
}
MATCHERS = {
    heading: [(term, re.compile(r"\b" + re.escape(term) + r"\b")) for term in terms]
    for heading, terms in TOPICS.items()
}
IDENTIFIER = re.compile(
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|"
    r"\b(?:\+?1[-. ]?)?(?:\(\d{3}\)|\b\d{3})[-. ]\d{3}[-. ]\d{4}\b|"
    r"\b\d{3}-\d{2}-\d{4}\b|"
    r"\b(?:patient name|medical record number|mrn|social security|"
    r"date of birth|phone number|home address)\s*:\s*\S|"
    r"\b(?:mr|mrs|ms|dr)\.\s+[A-Z][a-z]+",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Encounter:
    id: str
    patient_id: str
    day: str
    specialty: str
    provider_specialty: str
    reason_code: str
    specialty_basis: str


@dataclass(frozen=True)
class Note:
    id: str
    specialty: str
    sections: tuple


def csv_rows(path, columns):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = set(columns) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"{path.name} is missing columns: {', '.join(sorted(missing))}")
        yield from reader


def load_encounters(directory):
    patients = {row["Id"] for row in csv_rows(directory / "patients.csv", ("Id",))}
    provider_path = directory / "providers.csv"
    with provider_path.open(encoding="utf-8-sig", newline="") as stream:
        header = next(csv.reader(stream), [])
    specialty_field = "SPECIALITY" if "SPECIALITY" in header else "SPECIALTY"
    specialties = {
        alias: name
        for name, (_, aliases) in SPECIALTIES.items()
        for alias in aliases
    }
    providers = {
        row["Id"]: row[specialty_field].strip().upper()
        for row in csv_rows(provider_path, ("Id", specialty_field))
    }
    encounters = defaultdict(list)
    seen = set()
    for row in csv_rows(directory / "encounters.csv", ("Id", "PATIENT", "PROVIDER", "START")):
        encounter_id, patient_id = row["Id"], row["PATIENT"]
        provider_specialty = providers.get(row["PROVIDER"], "")
        specialty = specialties.get(provider_specialty)
        if not specialty or patient_id not in patients:
            continue
        reason_code = (row.get("REASONCODE") or "").strip()
        basis = "provider_specialty"
        routed_specialty = ROUTING_BY_REASON.get(reason_code)
        if specialty == "general medicine" and routed_specialty:
            specialty = routed_specialty
            basis = "encounter_reason_code"
        try:
            encounter_id = str(UUID(encounter_id))
            patient_id = str(UUID(patient_id))
            day = date.fromisoformat(row["START"][:10]).isoformat()
        except (ValueError, AttributeError, TypeError):
            continue
        if encounter_id in seen:
            continue
        seen.add(encounter_id)
        encounters[specialty].append(
            Encounter(encounter_id, patient_id, day, specialty, provider_specialty, reason_code, basis)
        )
    return encounters


def load_notes(path):
    source_specialties = {
        source.casefold(): name for name, (source, _) in SPECIALTIES.items()
    }
    notes = defaultdict(list)
    seen_ids, seen_text = set(), set()
    for row in csv_rows(path, ("", "medical_specialty", "transcription")):
        specialty = source_specialties.get(row["medical_specialty"].strip().casefold())
        source_id = row[""].strip()
        raw = row["transcription"] or ""
        if not specialty or not re.fullmatch(r"[0-9]+", source_id) or IDENTIFIER.search(raw):
            continue
        normalized = " ".join(raw.casefold().split())
        if source_id in seen_ids or normalized in seen_text:
            continue
        sections = tuple(
            (heading, tuple(term for term, pattern in terms if pattern.search(normalized)))
            for heading, terms in MATCHERS.items()
        )
        if sum(len(terms) for _, terms in sections) < 2:
            continue
        seen_ids.add(source_id)
        seen_text.add(normalized)
        notes[specialty].append(Note(source_id, specialty, sections))
    return notes


def choose_pairs(notes, encounters, count, seed):
    rng = random.Random(seed)
    pools = {}
    capacity = {}
    for specialty in SPECIALTIES:
        source = sorted(notes[specialty], key=lambda note: int(note.id))
        visits = sorted(encounters[specialty], key=lambda encounter: encounter.id)
        rng.shuffle(source)
        rng.shuffle(visits)
        capacity[specialty] = min(len(source), len(visits))
        pools[specialty] = deque(zip(source, visits))
    if sum(capacity.values()) < count:
        counts = ", ".join(f"{name}={total}" for name, total in capacity.items())
        raise ValueError(f"Need {count} matching records, found {sum(capacity.values())} ({counts})")

    pairs = []
    while len(pairs) < count:
        for pool in pools.values():
            if pool:
                pairs.append(pool.popleft())
                if len(pairs) == count:
                    break
    return pairs


def load_fonts(directory):
    return {
        "title": ImageFont.truetype(str(directory / "Arial Bold.ttf"), 82),
        "header": ImageFont.truetype(str(directory / "Arial Bold.ttf"), 44),
        "text": ImageFont.truetype(str(directory / "Arial.ttf"), 40),
        "hand": ImageFont.truetype(str(directory / "Bradley Hand Bold.ttf"), 60),
    }


def page(packet_id, number, heading, fonts):
    sheet = Image.new("L", SIZE, 255)
    draw = ImageDraw.Draw(sheet)
    draw.text((115, 105), "POLICYLENS  /  SYNTHETIC TEST DATA", font=fonts["text"], fill=42)
    draw.line((115, 172, 1415, 172), fill=120, width=3)
    draw.text((115, 225), heading, font=fonts["title"], fill=18)
    draw.line((115, 1790, 1415, 1790), fill=120, width=3)
    draw.text((115, 1830), f"{packet_id}  |  Page {number} of 2", font=fonts["text"], fill=42)
    return sheet, draw


def scan(sheet, rng):
    angle = rng.choice((-1, 1)) * rng.uniform(0.30, 1.20)
    tilted = sheet.rotate(angle, Image.Resampling.BICUBIC, fillcolor=251)
    grain = Image.frombytes("L", SIZE, rng.randbytes(SIZE[0] * SIZE[1]))
    return Image.blend(tilted, grain, rng.uniform(0.045, 0.080)).convert("RGB")


def render(path, note, encounter, fonts, rng):
    packet_id = path.stem
    cover, draw = page(packet_id, 1, "Fax Packet", fonts)
    fields = (
        ("Packet ID", packet_id),
        ("Intake specialty", encounter.specialty.title()),
        ("Synthetic patient ID", encounter.patient_id),
        ("Encounter date", encounter.day),
    )
    for index, (label, value) in enumerate(fields):
        top = 395 + index * 166
        draw.text((115, top), label, font=fonts["header"], fill=22)
        style = "hand" if label == "Encounter date" else "text"
        draw.text((115, top + 57), value, font=fonts[style], fill=25)
    draw.text((115, 1190), "Attachment: Clinical Notes (1 page)", font=fonts["text"], fill=22)

    clinical, draw = page(packet_id, 2, "Clinical Notes", fonts)
    draw.text((115, 380), "Source record topics", font=fonts["header"], fill=24)
    draw.text((115, 455), "Topics mentioned in a public sample note.", font=fonts["text"], fill=35)
    start = 575
    for heading, terms in note.sections:
        if not terms:
            continue
        draw.text((115, start), heading, font=fonts["header"], fill=22)
        text_line = ""
        start += 65
        for term in terms[:8]:
            proposed = f"{text_line}, {term}" if text_line else term
            if draw.textlength(proposed, font=fonts["text"]) > 1240:
                draw.text((115, start), text_line, font=fonts["text"], fill=32)
                text_line = term
                start += 57
            else:
                text_line = proposed
        draw.text((115, start), text_line, font=fonts["text"], fill=32)
        start += 120
    pages = [scan(cover, rng), scan(clinical, rng)]
    pages[0].save(
        path, "PDF", save_all=True, append_images=pages[1:], resolution=DPI,
        quality=73, title=packet_id, creationDate=PDF_TIMESTAMP, modDate=PDF_TIMESTAMP,
    )


def manifest_row(index, note, encounter):
    return {
        "packet_id": f"FAX-{index:04d}",
        "synthea_patient_id": encounter.patient_id,
        "encounter_id": encounter.id,
        "specialty": encounter.specialty.title(),
        "provider_specialty": encounter.provider_specialty,
        "specialty_basis": encounter.specialty_basis,
        "encounter_reason_code": encounter.reason_code or None,
        "source_note_id": note.id,
        "page_count": 2,
    }


def verify_pdf(path, page_count):
    with path.open("rb") as stream:
        pdf = PdfReader(stream)
        if len(pdf.pages) != page_count:
            raise ValueError(f"{path.name}: unexpected page count")
        for page in pdf.pages:
            if page.extract_text().strip() or not page.images:
                raise ValueError(f"{path.name}: expected an image-only PDF")


def verify_batch(output, expected):
    manifest = output / "manifest.jsonl"
    actual = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]
    if actual != expected:
        raise ValueError("Manifest does not match deterministic Synthea and MTSamples joins")
    filenames = {f"{row['packet_id']}.pdf" for row in actual}
    if filenames != {path.name for path in output.glob("*.pdf")}:
        raise ValueError("Manifest and output PDFs do not match")
    for row in actual:
        verify_pdf(output / f"{row['packet_id']}.pdf", row["page_count"])


def build_batch(output, pairs, expected, seed, fonts):
    output.mkdir()
    created = []
    try:
        rng = random.Random(seed)
        for (note, encounter), row in zip(pairs, expected):
            pdf = output / f"{row['packet_id']}.pdf"
            created.append(pdf)
            render(pdf, note, encounter, fonts, rng)
            verify_pdf(pdf, row["page_count"])
        manifest = output / "manifest.jsonl"
        created.append(manifest)
        manifest.write_text(
            "".join(json.dumps(row) + "\n" for row in expected), encoding="utf-8",
        )
    except (Exception, KeyboardInterrupt):
        for path in created:
            path.unlink(missing_ok=True)
        output.rmdir()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthea-csv", type=Path, default=ROOT.parent / "member_history" / "csv")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mtsamples", type=Path, default=ROOT.parent / "mtsamples.csv")
    parser.add_argument("--fonts", type=Path, default=FONTS)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--verify", action="store_true", help="Verify a previously generated batch")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")
    try:
        if not args.verify and args.output.exists():
            raise ValueError(f"Output already exists: {args.output}")
        notes = load_notes(args.mtsamples)
        encounters = load_encounters(args.synthea_csv)
        pairs = choose_pairs(notes, encounters, args.count, args.seed)
        expected = [
            manifest_row(index, note, encounter)
            for index, (note, encounter) in enumerate(pairs, 1)
        ]
        if args.verify:
            verify_batch(args.output, expected)
        else:
            build_batch(args.output, pairs, expected, args.seed, load_fonts(args.fonts))
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Fax packets: {error}\n")
    counts = Counter(row["specialty"] for row in expected)
    print(f"Verified {len(expected)} image-only fax packets in {args.output}")
    print(", ".join(f"{name}: {total}" for name, total in sorted(counts.items())))


if __name__ == "__main__":
    main()
