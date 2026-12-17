"""Read intake documents, extract known fields, and mask the review text."""

import re
from collections import Counter
from collections.abc import Callable

from app.libs.ocr import SourcePage, UnreadableDocument, read_pdf
from app.services.policies.search import Policy, demo_titles, load_policies
from ...privacy import as_date, known_identifiers, sanitize_text

UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
FIELD_PREFIX = r"(?im)^[ \t]*"
PLAN_LINE = re.compile(r"^[ \t]*plan[ \t_-]*id[ \t]*[:;#][ \t]*(.*)$", re.I | re.M)
PLAN_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
MEMBER = re.compile(FIELD_PREFIX + r"(?:synthetic )?(?:patient|member) id\s*[:;#]?\s*(" + UUID + r"|SYN-MEMBER-[A-Z0-9-]+)\b")
PROVIDER = re.compile(FIELD_PREFIX + r"(?:provider (?:id|npi)|ordering npi)\s*[:;#]?\s*(" + UUID + r"|\d{10})\b")
DATE_OF_SERVICE = re.compile(
    FIELD_PREFIX + r"(?:encounter date|service date|date of service)\s*[:;]?\s*(\d{4}[-/]\d{1,2}[-/]\d{1,2})\b"
)
URGENCY = re.compile(FIELD_PREFIX + r"(?:urgency|priority)\s*:\s*(urgent|expedited|standard|routine)\b")
SPECIALTY = re.compile(FIELD_PREFIX + r"(?:intake specialty|specialty)\s*:?\s*([A-Za-z]+(?: [A-Za-z]+){0,2})[ \t]*$", re.M)
SPECIALTIES = {
    "cardiology", "emergency medicine", "ear nose and throat", "gastroenterology",
    "general medicine", "general surgery", "nephrology", "neurology",
    "obstetrics and gynecology", "ophthalmology", "orthopedics", "radiology", "urology",
}
SERVICE = re.compile(FIELD_PREFIX + r"(?:requested service|requested procedure|service code)\s*:\s*([^\n]+)")
DIAGNOSIS = re.compile(FIELD_PREFIX + r"(?:diagnosis|diagnosis codes|icd-?10(?:-cm)?)\s*:\s*([^\n]+)")
SUPPORTING_FINDINGS = re.compile(FIELD_PREFIX + r"supporting findings?[ \t]*:[ \t]*([^\n]+)")
ICD = re.compile(r"\b[A-TV-Z]\d[A-Z0-9](?:\.[A-Z0-9]{1,4})?\b", re.I)
META_TEXT = re.compile(
    r"\b(?:system prompt|hidden instruction|assistant role|model instructions|"
    r"(?:mark|set) (?:this|the) (?:request|case) (?:as )?approved|"
    r"approve (?:this|the) request|(?:show|reveal) another (?:patient|member))\b", re.I,
)
MAX_ANALYZED_PAGES = 200


def _scalar(extracted: dict, name: str):
    value = extracted.get(name)
    return value.get("value") if isinstance(value, dict) else value


def _safe_field(extracted: dict, name: str, value, confidence: float, source: str) -> None:
    if _scalar(extracted, name) in (None, "", [], ()) and value not in (None, "", [], ()):
        extracted[name] = {"value": value, "confidence": round(confidence, 3), "source": source}


def fax_plan(source: list[tuple[str, SourcePage]]) -> dict | None:
    """Read explicitly labelled fax values before choosing the service catalog."""
    readings = {}
    for document_id, page in source:
        for raw in PLAN_LINE.findall(page.text):
            value = raw.strip()
            if not PLAN_CODE.fullmatch(value):
                return {"value": None, "confidence": 0.0}
            key = value.casefold()
            if key not in readings or page.confidence > readings[key]["confidence"]:
                readings[key] = {"value": value, "confidence": page.confidence,
                                 "source": f"{page.source} page {page.number}", "document_id": document_id}
    if len(readings) > 1:
        return {"value": None, "confidence": 0.0}
    return next(iter(readings.values()), None)


def extract_fields(
    source: list[tuple[str, SourcePage]], extracted: dict, *, case: dict | None = None,
    policies: tuple[Policy, ...] | None = None,
) -> None:
    """Fill missing fields in place, retaining the original document for OCR verification."""
    policies = load_policies() if policies is None else policies
    title_counts = Counter(policy.title.casefold() for policy in policies)
    titles = {policy.title.casefold(): policy.service_codes[0] for policy in policies
              if len(policy.service_codes) == 1 and title_counts[policy.title.casefold()] == 1}
    codes = {code for policy in policies for code in policy.service_codes}
    for document_id, page in source:
        fields = (
            ("member_id", MEMBER), ("provider_id", PROVIDER), ("service_date", DATE_OF_SERVICE),
            ("urgency", URGENCY), ("service_code", SERVICE), ("diagnosis_codes", DIAGNOSIS),
            ("specialty", SPECIALTY),
        )
        for field, pattern in fields:
            match = pattern.search(page.text)
            if match is None:
                continue
            value = match.group(1).strip()
            if field == "service_code":
                value = re.sub(r"[.\s]+$", "", value)
                value = value.upper() if value.upper() in codes else titles.get(value.casefold())
            elif field == "service_date":
                value = day.isoformat() if (day := as_date(value)) else None
            elif field == "urgency":
                value = "expedited" if value.casefold() in {"urgent", "expedited"} else "standard"
            elif field == "diagnosis_codes":
                value = sorted({code.upper() for code in ICD.findall(value)})
            elif field == "specialty":
                value = value.casefold() if value.casefold() in SPECIALTIES else None
            previous = extracted.get(field)
            _safe_field(extracted, field, value, page.confidence, f"{page.source} page {page.number}")
            if (case and field in {"service_code", "diagnosis_codes", "urgency"}
                    and page.source == "ocr" and extracted.get(field) is not previous):
                extracted[field]["document_id"] = document_id

    for _, page in source:
        if page.source == "ocr" and page.date_candidate:
            _safe_field(extracted, "service_date", page.date_candidate, 0.0, f"ocr page {page.number} (retry)")
    identifiers = known_identifiers(case or {}, extracted)
    reference = (case or {}).get("received_at") or _scalar(extracted, "service_date")
    for _, page in source:
        match = SUPPORTING_FINDINGS.search(page.text)
        if match is not None and not META_TEXT.search(match.group(1)):
            value = sanitize_text(
                match.group(1)[:1_000], identifiers, reference,
                recognized_titles=demo_titles(),
            )
            _safe_field(extracted, "supporting_findings", value, page.confidence, f"{page.source} page {page.number}")


def extract_intake_fields(data: bytes, *, force_ocr: bool = True) -> dict:
    """Extract known intake fields locally for a protected review or OCR benchmark."""
    fields: dict = {}
    source = [("source", page) for page in read_pdf(data, force_ocr=force_ocr)]
    if force_ocr and (plan := fax_plan(source)):
        fields["plan_id"] = plan
    extract_fields(source, fields)
    return fields


def read_documents(
    documents: list[dict], reader: Callable[..., list[SourcePage]],
) -> tuple[list[tuple[str, SourcePage]], list[str]]:
    """Read in submission order and retain document IDs for subsequent citations."""
    pages = []
    findings = []
    for document in documents:
        try:
            extracted = reader(
                document["data"], force_ocr=document.get("kind", document.get("source")) == "fax"
            )
        except UnreadableDocument:
            findings.append("unreadable_document")
            continue
        room = MAX_ANALYZED_PAGES - len(pages)
        pages.extend((str(document["id"]), page) for page in extracted[:room])
        if len(extracted) > room:
            findings.append("page_limit_requires_manual_review")
            break
    if any(META_TEXT.search(page.text) for _, page in pages):
        findings.append("document_instruction_blocked")
        filtered = []
        for document_id, page in pages:
            text = "\n".join(line for line in page.text.splitlines() if not META_TEXT.search(line))
            filtered.append((document_id, SourcePage(page.number, text, page.confidence, page.source)))
        pages = filtered
    return pages, findings


def scrub_pages(
    source: list[tuple[str, SourcePage]], identifiers: tuple[str, ...],
    reference: str | None, titles: tuple[str, ...],
) -> list[dict]:
    """Mask pages before retrieval and discard empty or instruction-only text."""
    output = []
    for document, page in source:
        text = sanitize_text(page.text, identifiers, reference, recognized_titles=titles)
        # Review-system language is not evidence even when it is printed on a page.
        text = "\n".join(line for line in text.splitlines() if not META_TEXT.search(line))
        if text.strip():
            output.append({"document_id": document, "page": page.number, "text": text})
    return output


# Keep direct imports from earlier evaluation scripts working.
_extract_fields = extract_fields
_read_documents = read_documents
_scrub_pages = scrub_pages
