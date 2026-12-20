"""Match model quotations to retrieved text before applying clinical rules."""

import re
from typing import NamedTuple

from app.services.policies.search import Criterion, Passage, Policy
from .assessment import Finding
from .clinical_rules import evaluate_support
from .passages import normalize_text

# PDF extraction can place the synthetic page footer before the first paragraph.
PAGE_MARKER = re.compile(r"^PolicyLens \| Synthetic evaluation material Page \d+(?:\s+|$)", re.I)
DEMO_HEADER = re.compile(
    r"^Synthetic data for evaluation only CASE-SYN-\d{3}-(?:[A-Z]|EDGE\d{2}) (?=Clinician request note )"
)


class PathOutcome(NamedTuple):
    status: str
    citation: dict | None
    reason: str


def validate_path(
    policy: Policy, criterion: Criterion, path_text: str, passages: list[Passage],
    finding: Finding | None, *, duplicate: bool,
) -> PathOutcome:
    """Only one model finding with a verified quotation can support a path."""
    if finding is None:
        reason = "duplicate_finding" if duplicate else "missing_finding"
        return PathOutcome("unclear", None, reason)

    passage = next((p for p in passages if p.key == finding.passage), None)
    excerpt = _match_excerpt(passage, finding.excerpt) if passage else None
    # Strip template metadata for assessment only. Keep clinical qualifiers and the exact citation.
    body = DEMO_HEADER.sub("", PAGE_MARKER.sub("", excerpt or ""))
    if passage is None or excerpt is None or len(body) < 12:
        return PathOutcome("unclear", None, "invalid_citation")

    status, reason = evaluate_support(policy, criterion, path_text, body, finding.result, passages)
    citation = {"document_id": passage.document_id, "page": passage.page, "excerpt": excerpt}
    return PathOutcome(status, citation, reason)


def _match_excerpt(passage: Passage, value: str | None) -> str | None:
    if value is None:
        return None
    excerpt = normalize_text(value)
    if len(excerpt) < 12 or "[redacted]" in excerpt.casefold():
        return None
    offset = passage.text.casefold().find(excerpt.casefold())
    if offset < 0:
        return None
    if offset > 0 and passage.text[offset - 1].isalnum() and excerpt[0].isalnum():
        return None
    end = offset + len(excerpt)
    if end < len(passage.text) and passage.text[end].isalnum() and excerpt[-1].isalnum():
        return None
    return passage.text[offset:end]
