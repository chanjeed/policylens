"""Build overlapping clinical passages and load passages for an exact policy edition."""

from collections.abc import Callable, Iterator
from functools import lru_cache
from pathlib import Path

from app.libs.ai.model_client import AnalysisUnavailable
from app.libs.ocr import UnreadableDocument, read_pdf
from app.services.policies.search import Passage, Policy
from ...privacy import dataset_root

MAX_PASSAGES = 320
PASSAGE_LENGTH = 1_050
PASSAGE_OVERLAP = 160


def normalize_text(text: str) -> str:
    return " ".join(text.split())


def _page_chunks(text: str) -> Iterator[str]:
    """Overlap whole words where possible so a boundary need not split a sentence."""
    text = normalize_text(text)
    while len(text) > PASSAGE_LENGTH:
        boundary = text.rfind(" ", 0, PASSAGE_LENGTH)
        if boundary <= 0:
            boundary = PASSAGE_LENGTH
        yield text[:boundary]
        offset = text.find(" ", max(0, boundary - PASSAGE_OVERLAP), boundary)
        text = text[offset if offset > 0 else boundary:].strip()
    if text:
        yield text


def build_passages(pages: list[dict]) -> list[Passage]:
    """Number passages across documents but retain each original page for citations."""
    result = []
    for page in pages:
        for chunk in _page_chunks(page["text"]):
            result.append(Passage(f"P{len(result) + 1}", page["document_id"], page["page"], chunk))
    return result


@lru_cache(maxsize=40)
def bundled_policy_passages(root: Path, policy: Policy) -> tuple[Passage, ...]:
    path = root / "synthetic_policies" / policy.path
    try:
        pages = read_pdf(path.read_bytes())
    except (OSError, UnreadableDocument):
        raise AnalysisUnavailable("The versioned coverage document is unavailable.") from None
    return tuple(build_passages([
        {"document_id": policy.id, "page": page.number, "text": page.text} for page in pages
    ]))


def policy_passages(document_id: str, pages: list[str], selected: set[int] | None = None) -> list[Passage]:
    return build_passages([
        {"document_id": document_id, "page": number, "text": text}
        for number, text in enumerate(pages, 1)
        if selected is None or number in selected
    ])


def rule_page_numbers(policy: Policy) -> set[int]:
    return {page for criterion in policy.criteria for page in (criterion.page, *criterion.supporting_pages)}


def load_rules(policy: Policy, read_policy_pages: Callable[[str], list[str]] | None) -> list[Passage]:
    """Use bundled rules or the cited pages of the selected library edition."""
    if not policy.record_id:
        return list(bundled_policy_passages(dataset_root(), policy))
    if read_policy_pages is None:
        raise AnalysisUnavailable("The library reader is unavailable.")
    numbers = rule_page_numbers(policy)
    return policy_passages(policy.id, read_policy_pages(policy.record_id), numbers)


# Compatibility for existing analysis, Copilot and evaluation imports.
_normalized = normalize_text
_passages = build_passages
_load_rules = load_rules
_policy_passages = bundled_policy_passages
