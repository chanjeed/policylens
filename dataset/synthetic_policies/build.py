"""Build synthetic policy PDFs and their labelled evaluation cases."""

import argparse
import json
import re
from string import Template
from pathlib import Path
from xml.sax.saxutils import escape

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "policies.json"
PLAN = "DEMO-HEALTH"
STYLES = getSampleStyleSheet()
STYLES["Title"].textColor = colors.HexColor("#183153")
STYLES["Normal"].spaceAfter = 8


def write_pdf(path, title, sections):
    path.parent.mkdir(parents=True, exist_ok=True)
    story = [
        Paragraph("Synthetic data for evaluation only", STYLES["Heading2"]),
        Paragraph(escape(title), STYLES["Title"]),
        Spacer(1, 12),
    ]
    for section in sections:
        if section is None:
            story.append(PageBreak())
            continue
        heading, body = section
        story.extend(
            [
                Paragraph(escape(heading), STYLES["Heading2"]),
                Paragraph(escape(body).replace("\n", "<br/>"), STYLES["Normal"]),
            ]
        )
    SimpleDocTemplate(
        str(path), pagesize=letter, title=title, author="PolicyLens",
        invariant=1,
    ).build(story, onFirstPage=page_footer, onLaterPages=page_footer)


def page_footer(canvas, document):
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(colors.HexColor("#475569"))
    canvas.drawString(72, 42, "PolicyLens | Synthetic evaluation material")
    canvas.drawRightString(540, 42, f"Page {document.page}")


def pdf_pages(path, expected_count):
    pages = [
        " ".join((page.extract_text() or "").split())
        for page in PdfReader(path).pages
    ]
    if len(pages) != expected_count:
        raise ValueError(f"Expected {expected_count} pages: {path}")
    return pages


def unlabelled_text(text, policy_id):
    replacements = {
        f"satisfy {policy_id}-C2": "satisfy the clinical evidence requirement",
        f"{policy_id}-C1": "Requested service",
        f"{policy_id}-C2": "Clinical evidence",
        f"{policy_id}-C3": "Supporting document",
        "three numbered criteria": "three requirements",
        "Criterion 2": "The clinical evidence requirement",
        "Alternative pathway for criterion 2": "Alternative pathway for clinical evidence",
        "criterion by criterion": "one requirement at a time",
        "all required criteria": "all requirements",
        "criteria": "requirements",
        "criterion": "requirement",
    }
    for phrase, replacement in replacements.items():
        text = text.replace(phrase, replacement)
    return text


def build_policy(item, *, variant=None):
    code = f"SYN-SVC-{item['number']:03d}"
    policy_id = f"SYN-{item['number']:03d}"
    title = item["title"]
    policy_file = Path("pdf") / f"{policy_id}_v1_{title.replace(' ', '_')}.pdf"
    criteria = [
        f"The clinician's note expressly requests {title}.",
        item["criterion"],
        f"The submitted packet includes a {item['document']}.",
    ]
    layout = item.get("document_layout")
    if layout:
        fields = {
            **item, "policy_id": policy_id, "plan": PLAN, "code": code,
            **{f"criterion_{index}": value for index, value in enumerate(criteria, 1)},
        }
        sections = []
        for page in layout["pages"]:
            if sections:
                sections.append(None)
            sections.extend(
                (Template(heading).substitute(fields), Template(body).substitute(fields))
                for heading, body in page
            )
        page_count = len(layout["pages"])
        criterion_pages = layout["criterion_pages"]
        documentation_page = layout["documentation_page"]
        limitations_page = layout["limitations_page"]
    else:
        sections = [
            ("Policy information", f"{policy_id} | Version 1 | Plan {PLAN} | Service {code}"),
            ("Effective date", "December 12, 2026"),
            ("Coverage guidance", item["scope"]),
            ("Coverage indications", "Apply all three criteria below. A criterion with alternative pathways is met when evidence supports at least one of them."),
            *[(f"{policy_id}-C{index}", criterion) for index, criterion in enumerate(criteria, 1)],
            ("Limitations and exclusions", item["limitations"]),
            None,
            ("Coding and applicability", f"{code} is a synthetic service code used only for {title} under Demo Health Plan."),
            ("Documentation requirements", f"A clinician's request note and supporting documentation are required. {item['documentation']}"),
            ("Utilization guidance", "Review each request against the documented episode of care. Route requests outside the scope of this policy to a clinical reviewer."),
            ("Reading the evidence", "Record met when the document supports the criterion, not met when it explicitly contradicts the required condition, and unclear when the relevant evidence is absent or inconclusive."),
            ("Recommendation", "Recommend approval when all criteria are met. Pend for clinical review when any criterion is not met or unclear."),
            ("Revision history", "Version 1. Initial synthetic release for software evaluation."),
        ]
        page_count = 2
        criterion_pages = [1, 1, 1]
        documentation_page = 2
        limitations_page = 1
    limitations = item["limitations"]
    if variant:
        policy_file = Path("variants") / variant / policy_file.name
        header = (
            f"Policy Title: {title}\nPolicy ID: {policy_id}\nVersion: 1\n"
            f"Plan ID: {PLAN}\nService Code: {code}"
        )
        sections[0] = (sections[0][0], header)
    if variant == "unlabelled":
        limitations = unlabelled_text(limitations, policy_id)
        sections = [
            tuple(unlabelled_text(text, policy_id) for text in section) if section else None
            for section in sections
        ]
    elif variant == "easy":
        for i, section in enumerate(sections):
            if section and section[1] in criteria:
                sections[i] = (section[0], "Criterion: " + section[1])
    write_pdf(ROOT / policy_file, title, sections)
    pages = pdf_pages(ROOT / policy_file, page_count)
    if variant and header not in PdfReader(ROOT / policy_file).pages[0].extract_text():
        raise ValueError(f"Missing labelled policy fields: {policy_id}")
    if variant == "unlabelled" and re.search(r"criteri|\bC\d+\b", " ".join(pages), re.I):
        raise ValueError(f"Unexpected rule label: {policy_id}")
    for excerpt in (policy_id, code):
        if excerpt not in pages[0]:
            raise ValueError(f"Missing policy identification: {policy_id}")
    for index, (criterion, page) in enumerate(zip(criteria, criterion_pages), 1):
        expected_text = "Criterion: " + criterion if variant == "easy" else criterion
        if expected_text not in pages[page-1]:
            raise ValueError(f"Missing criterion {index} on page {page}: {policy_id}")
    if limitations not in pages[limitations_page-1]:
        raise ValueError(f"Missing limitations: {policy_id}")
    if item["documentation"] not in pages[documentation_page-1]:
        raise ValueError(f"Missing documentation guidance: {policy_id}")
    if variant:
        return
    metadata = {
        "policy_id": policy_id, "version": "1", "plan_id": PLAN,
        "service_type": item["service_type"], "service_codes": [code],
        "path": policy_file.as_posix(), "effective_date": "2026-12-12",
        "scope": item["scope"], "limitations": item["limitations"],
        "documentation_page": documentation_page,
        "criteria": [
            {
                "criterion_id": f"{policy_id}-C{index}", "criterion_text": criterion,
                "required_documents": ["clinician request note" if index < 3 else item["document"]],
                "page": criterion_pages[index-1],
            }
            for index, criterion in enumerate(criteria, 1)
        ],
    }
    if item.get("any_of"):
        metadata["criteria"][1]["any_of"] = item["any_of"]
    if layout:
        alternative_page = layout["alternative_page"]
        if f"{policy_id}-C2" not in pages[alternative_page-1]:
            raise ValueError(f"Missing alternative-pathway reference: {policy_id}")
        metadata["criteria"][1]["supporting_pages"] = [alternative_page]
    return metadata, build_evaluation_cases(item, metadata)


def build_evaluation_cases(item, policy):
    title = item["title"]
    request = f"Requested service: {title}."
    document = f"Included supporting document: {item['document']}."
    missing_document = f"The submitted packet explicitly excludes the {item['document']}."
    positive = item["positive"]
    negative = item["negative"]
    followup = item["followup_positive"]

    # Each scenario specifies the evidence passage and expected state for C1, C2, and C3.
    scenarios = {
        "A": (("met", request), ("met", positive), ("met", document)),
        "B": (("met", request), ("not_met", negative), ("met", document)),
        "C": (("met", request), ("unclear", None), ("met", document)),
        "F": (("not_met", f"The clinician explicitly states that {title} was not requested."),
              ("met", followup), ("met", document)),
        "G": (("unclear", None), ("met", followup), ("met", document)),
        "H": (("met", request),
              ("unclear", f"Two unreconciled notes for the current request disagree. Note 1: {positive} Note 2: {negative}"),
              ("met", document)),
        "I": (("met", request), ("not_met", negative), ("not_met", missing_document)),
        "K": (("met", request), ("met", followup), ("met", document)),
    }
    if "alternative" in item:
        scenarios["D"] = (("met", request), ("met", item["alternative"]), ("met", document))
        scenarios["E"] = (("met", request), ("met", positive), ("unclear", None))
    else:
        scenarios["J"] = (("met", request), ("met", followup), ("not_met", missing_document))
        scenarios["L"] = (
            ("met", request),
            ("unclear", f"The following record is for a different episode: {positive} The current request has no corresponding clinical findings."),
            ("met", document),
        )

    return [
        review_label(write_evaluation_case(policy, suffix, findings))
        for suffix, findings in sorted(scenarios.items())
    ]


def review_label(case):
    """Apply evidence-specific decisions without changing the source notes."""
    key = case["case_id"]
    request, clinical, _ = case["expected_criteria"]
    # Attachment names cannot supply a missing clinical qualifier. Apply each
    # correction to all scenarios that reuse the same incomplete observation.
    if key in {
        "CASE-SYN-001-F", "CASE-SYN-001-G", "CASE-SYN-001-K",  # type of care
        "CASE-SYN-006-F", "CASE-SYN-006-G", "CASE-SYN-006-J", "CASE-SYN-006-K",  # study type
        "CASE-SYN-011-A", "CASE-SYN-011-F", "CASE-SYN-011-G", "CASE-SYN-011-J", "CASE-SYN-011-K",
        "CASE-SYN-019-A",  # limb measured
        "CASE-SYN-020-A",  # visual cause
    }:
        clinical["result"] = "unclear"
    elif key == "CASE-SYN-012-F":
        # Explicit denial conflicts with the surgeon's current fusion request.
        request["result"] = "unclear"
    elif key == "CASE-SYN-012-G":
        request.update(result="met", citation=clinical["citation"].copy())
    case["expected_recommendation"] = (
        "approve" if all(c["result"] == "met" for c in case["expected_criteria"])
        else "pend_for_review"
    )
    return case


def write_evaluation_case(policy, suffix, findings):
    policy_id = policy["policy_id"]
    case_id = f"CASE-{policy_id}-{suffix}"
    attachment = Path("evaluation") / "attachments" / f"{case_id}.pdf"
    citation_pages = (1, 1, 1)
    headings = ("Clinician request note", "Recorded observation", "Packet manifest")
    passages = [
        (heading, excerpt)
        for heading, (_, excerpt) in zip(headings, findings)
        if excerpt is not None
    ]
    if suffix == "K":
        context = [
            ("Transmission cover sheet", "The sender transmitted a packet for the current request. Administrative confirmation records receipt of the packet."),
        ]
        if policy_id == "SYN-001":
            context.extend([
                ("Prior episode file index", "The archive includes a completed imaging request for a separate episode. That request was closed before the current episode."),
                ("Scheduling note", "A tentative appointment is entered for the proposed examination. The schedule records a planned appointment only."),
                ("Intake review log", "The intake coordinator confirmed legibility and routed the packet to the clinical queue for evaluation against the active policy."),
                ("Records transfer note", "The current clinician note and the supporting summary were sent as separate documents. The next pages contain the relevant passages."),
            ])
        request, observation, documentation = passages
        sections = [request]
        for entry in context:
            sections.extend((None, entry))
        sections.extend((None, observation, None, documentation))
        citation_pages = (1, len(context) + 2, len(context) + 3)
    else:
        sections = passages

    write_pdf(ROOT / attachment, case_id, sections)
    note_pages = pdf_pages(ROOT / attachment, max(citation_pages))
    criteria = []
    for criterion, (result, excerpt), page in zip(policy["criteria"], findings, citation_pages):
        citation = None
        if excerpt is not None:
            if excerpt not in note_pages[page - 1]:
                raise ValueError(f"Missing evidence on page {page}: {attachment}")
            citation = {"path": attachment.as_posix(), "page": page, "excerpt": excerpt}
        criteria.append({"criterion_id": criterion["criterion_id"], "result": result, "citation": citation})

    return {
        "case_id": case_id,
        "plan_id": policy["plan_id"],
        "service_code": policy["service_codes"][0],
        "policy_id": policy_id,
        "policy_version": policy["version"],
        "attachment": attachment.as_posix(),
        "expected_recommendation": (
            "approve" if all(criterion["result"] == "met" for criterion in criteria)
            else "pend_for_review"
        ),
        "expected_criteria": criteria,
    }


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pilot", action="store_true", help="Build only the first policy and its cases")
    mode.add_argument("--easy", dest="variant", action="store_const", const="easy",
                      help="Build only the labelled policy variants")
    mode.add_argument("--unlabelled", dest="variant", action="store_const", const="unlabelled",
                      help="Build only the policies without rule labels or rule IDs")
    args = parser.parse_args()
    rows = json.loads(SOURCE.read_text(encoding="utf-8"))
    expected = [1] if args.pilot else list(range(1, 21))
    selected = rows[:1] if args.pilot else rows
    if [row["number"] for row in selected] != expected:
        raise ValueError("Unexpected source policy identifiers")
    if args.variant:
        for row in selected:
            build_policy(row, variant=args.variant)
        print(f"Verified {len(selected)} {args.variant} policy PDFs")
        return
    policies = []
    cases = []
    for row in selected:
        policy, examples = build_policy(row)
        policies.append(policy)
        cases.extend(examples)
    if len(cases) != 10 * len(selected) or len({case["case_id"] for case in cases}) != len(cases):
        raise ValueError("Expected ten distinct evaluation cases per policy")
    if args.pilot:
        print(f"Verified 1 pilot policy and {len(cases)} cases")
        return
    write_json(ROOT / "policy_manifest.json", policies)
    write_json(ROOT / "evaluation" / "labelled_cases.json", cases)
    print(f"Verified {len(policies)} policy PDFs and {len(cases)} labelled case attachments")


if __name__ == "__main__":
    main()
