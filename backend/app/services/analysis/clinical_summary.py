"""Build a short extractive overview from the same masked pages as the PDF viewer."""

import re

from app.services.policies.search import Passage
from .assessment import evidence_sources
from .passages import normalize_text


HEADING = re.compile(
    r"^[ \t]*(?:chief complaint|presenting symptoms?|history of present illness|previous treatment|"
    r"recorded observation|clinical findings?|supporting findings?|assessment|requested service)"
    r"(?:[ \t]*:[ \t]*|[ \t]*\n[ \t]*)([^\n]+)", re.I | re.M,
)


def selected_excerpts(ids: list[str], pages: list[dict], evidence: list[list[Passage]]) -> list[dict]:
    """Resolve only IDs supplied to the model, never generated page numbers."""
    if not ids:
        return []
    passages = {p.key: p for ranked in evidence for p in ranked}
    page_text = {(page["document_id"], page["page"]): page["text"] for page in pages}
    sources = evidence_sources(list(passages.values()), page_text)
    selected = []
    for source_id in ids:
        if source_id in sources:
            key, text = sources[source_id]
            passage = passages[key]
            selected.append({"document_id": passage.document_id, "page": passage.page, "text": text})
    return selected


def clinical_summary(result: dict, selected: list[dict] | None = None) -> list[dict]:
    """Never use model-authored prose or copy a citation from another document version."""
    if "document_instruction_blocked" in result.get("review_flags", []):
        return []
    pages = {
        (page["document_id"], page["page"]): page["text"]
        for page in result.get("pages", [])
        if page.get("document_id") and type(page.get("page")) is int
        and 1 <= page["page"] <= 200 and isinstance(page.get("text"), str)
    }
    candidates = list(selected or [])
    if "clinical_summary" not in result:
        for (doc, number), raw in pages.items():
            for match in HEADING.finditer(raw):
                if match.group(1).strip() not in {"", "[redacted]"}:
                    candidates.append({"document_id": doc, "page": number, "text": match.group()})
    excerpts = []
    for citation in candidates:
        doc, number = citation.get("document_id"), citation.get("page")
        text = normalize_text(citation.get("text") or "")
        if not text or text == "[redacted]" or len(text) > 480 or text not in normalize_text(pages.get((doc, number), "")):
            continue
        if not any(text == other["text"] for other in excerpts):
            excerpts.append({"document_id": doc, "page": number, "text": text})
            if len(excerpts) == 5:
                break
    return excerpts
