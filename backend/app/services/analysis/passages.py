"""Build overlapping clinical passages and load passages for an exact policy edition."""

from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from app.libs.ai.model_client import AnalysisUnavailable
from app.libs.ocr import UnreadableDocument, read_pdf
from app.services.policies.search import Passage, Policy
from ...privacy import dataset_root

MAX_PASSAGES = 320
PASSAGE_LENGTH = 1_050


def _normalized(text: str) -> str:
    return " ".join(text.split())


def _passages(pages: list[dict]) -> list[Passage]:
    result = []
    for page in pages:
        text = _normalized(page["text"])
        while text:
            if len(text) <= PASSAGE_LENGTH:
                head, text = text, ""
            else:
                boundary = text.rfind(" ", 0, PASSAGE_LENGTH)
                if boundary <= 0:
                    boundary = PASSAGE_LENGTH
                head = text[:boundary]
                # Overlap protects sentences that cross a passage boundary.
                offset = text.find(" ", max(0, boundary - 160), boundary)
                text = text[max(1, offset if offset > 0 else boundary):].strip()
            result.append(Passage(f"P{len(result) + 1}", page["document_id"], page["page"], head))
    return result


@lru_cache(maxsize=40)
def _policy_passages(root: Path, policy: Policy) -> tuple[Passage, ...]:
    path = root / "synthetic_policies" / policy.path
    try:
        pages = read_pdf(path.read_bytes())
    except (OSError, UnreadableDocument):
        raise AnalysisUnavailable("The versioned coverage document is unavailable.") from None
    return tuple(_passages([
        {"document_id": policy.id, "page": page.number, "text": page.text} for page in pages
    ]))


def policy_passages(document_id: str, pages: list[str], selected: set[int] | None = None) -> list[Passage]:
    return _passages([
        {"document_id": document_id, "page": number, "text": text}
        for number, text in enumerate(pages, 1)
        if selected is None or number in selected
    ])


def _load_rules(policy: Policy, read_policy_pages: Callable[[str], list[str]] | None) -> list[Passage]:
    if not policy.record_id:
        return list(_policy_passages(dataset_root(), policy))
    if read_policy_pages is None:
        raise AnalysisUnavailable("The library reader is unavailable.")
    numbers = {page for criterion in policy.criteria for page in (criterion.page, *criterion.supporting_pages)}
    return policy_passages(policy.id, read_policy_pages(policy.record_id), numbers)
