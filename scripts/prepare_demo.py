"""Build a matched image-only FAX and portal submission from synthetic notes."""

import argparse
import base64
import json
from pathlib import Path
import textwrap

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
MEMBER_ID = "10000000-0000-4000-8000-000000000001"
PROVIDER_ID = "10000000-0000-4000-8000-000000000002"
REQUEST_ID = "POLICYLENS-DEMO-MRI"


def raster_page(text: str) -> Image.Image:
    sheet = Image.new("RGB", (1650, 2200), "white")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=45)
    y = 110
    for paragraph in text.splitlines():
        for line in textwrap.wrap(paragraph, width=58) or [""]:
            draw.text((100, y), line, font=font, fill="black")
            y += 58
    if y > 2150:
        raise ValueError("Demo text no longer fits on a single FAX page")
    return sheet


def prepare(output: Path, variant: str) -> None:
    root = ROOT / "dataset/synthetic_policies"
    cases = json.loads((root / "evaluation/labelled_cases.json").read_text())
    case = next(item for item in cases if item["case_id"] == f"CASE-SYN-001-{variant}")
    policies = json.loads((root / "policy_manifest.json").read_text())
    policy = next(item for item in policies if (item["policy_id"], item["version"]) == (
        case["policy_id"], case["policy_version"]
    ))
    service_date = policy["effective_date"]
    source = root / case["attachment"]
    cover = "\n".join([
        "PolicyLens synthetic FAX",
        f"Request reference: {REQUEST_ID}",
        f"Synthetic patient ID: {MEMBER_ID}",
        f"Provider ID: {PROVIDER_ID}",
        f"Service date: {service_date}",
        "Urgency: expedited",
        f"Requested service: {case['service_code']}",
        "Diagnosis codes: M54.50",
    ])
    pdf = PdfReader(source)
    pages = [raster_page(cover), *(raster_page(page.extract_text() or "") for page in pdf.pages)]
    output.mkdir(parents=True, exist_ok=True)
    pages[0].save(output / "fax.pdf", append_images=pages[1:], save_all=True, resolution=200)
    payload = {
        "external_id": REQUEST_ID,
        "submission_id": f"{REQUEST_ID}-{variant}-portal",
        "member_id": MEMBER_ID,
        "service_code": case["service_code"],
        "policy_id": case["policy_id"],
        "plan_id": case["plan_id"],
        "diagnosis_codes": ["M54.50"],
        "service_date": service_date,
        "urgency": "expedited",
        "documents": [{
            "filename": source.name,
            "content_base64": base64.b64encode(source.read_bytes()).decode("ascii"),
        }],
    }
    (output / "portal.json").write_text(json.dumps(payload, indent=2) + "\n")
    expected = {key: payload[key] for key in (
        "member_id", "service_code", "diagnosis_codes", "service_date", "urgency"
    )}
    expected["provider_id"] = PROVIDER_ID
    manifest = {"filename": "fax.pdf", "expected": expected}
    (output / "ocr-manifest.jsonl").write_text(json.dumps(manifest) + "\n")
    print(f"Created synthetic demo files in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".artifacts/demo")
    parser.add_argument("--variant", choices=("A", "B", "E"), default="E")
    args = parser.parse_args()
    prepare(args.output, args.variant)
