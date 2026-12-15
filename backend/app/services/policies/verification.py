"""Require page-level source evidence before showing suggestions to an editor."""

import re

from app.libs.ai.model_client import AnalysisUnavailable
from app.privacy import DATE, as_date
from . import lcd_candidates
from .extraction_models import ProposedCriterion, Suggestions


EFFECTIVE_DATE = re.compile(
    r"\b(?:(revision|original)\s+)?effective date\s*:?\s*"
    r"(?:for services performed on or after\s+)?(" + DATE.pattern + r")", re.I,
)


def effective_date(pages: list[str]) -> str:
    # The model boundary masks all dates. Read only explicitly labelled policy dates here.
    first = ""
    for page in pages:
        for match in EFFECTIVE_DATE.finditer(page):
            day = as_date(match[2])
            if day and (match[1] or "").lower() == "revision":
                return day.isoformat()
            if day and not first:
                first = day.isoformat()
    return first


def _alternatives(text: str, candidates: list[str]) -> list[str]:
    # Each branch replaces the full rule during matching. Reject partial splits.
    if len(candidates) < 2 or re.search(r"\band\b|[()/]|\b(?:unless|except|only if)\b", text, re.I):
        return []
    paths = [" ".join(value.split()).rstrip(".,;") for value in candidates]
    if any(len(path.split()) < 2 for path in paths) or len(set(paths)) != len(paths):
        return []
    pattern = r"[,;]? (?i:or) ".join(map(re.escape, paths))
    return paths if re.fullmatch(pattern + r"[.;]?", text) else []


def _support(item: ProposedCriterion, selected: dict[int, str]) -> list[int]:
    pages = set()
    for passage in item.supporting_pages:
        quote = " ".join(passage.quote.split())
        if (passage.page != item.page and len(quote.split()) >= 3
                and "[redacted]" not in quote and "[date]" not in quote
                and quote in " ".join(selected.get(passage.page, "").split())):
            pages.add(passage.page)
    return sorted(pages)


def verify_suggestions(suggestions: Suggestions, selected: dict[int, str], pages: list[str]) -> dict:
    criteria = []
    for number, item in enumerate(suggestions.criteria, 1):
        text = " ".join(item.text.split())
        source = " ".join(selected.get(item.page, "").split())
        if text not in source or "[redacted]" in text or "[date]" in text:
            raise AnalysisUnavailable("The proposed criterion could not be verified on its source page.")
        # A model can attach a label to a different criterion on the same page.
        # Only keep names found in this verified excerpt, never the page alone.
        documents = {}
        for suggestion in suggestions.criteria:
            if suggestion.page == item.page:
                for name in suggestion.required_documents:
                    label = " ".join(name.split())
                    if label.casefold() in text.casefold():
                        documents.setdefault(label.casefold(), label)
        criteria.append({
            "id": f"C{number}", "page": item.page, "text": text,
            "required_documents": list(documents.values()), "supporting_pages": _support(item, selected),
            "any_of": _alternatives(text, item.any_of),
        })
    return {
        **suggestions.model_dump(exclude={"criteria"}),
        "effective_date": effective_date(pages),
        "criteria": criteria,
    }


def verify_excerpts(
    pages: list[str], excerpts: list[lcd_candidates.Passage], categories: list[str], *,
    labelled: bool,
) -> list[dict]:
    """The model supplies only the category. Keep text and page from the PDF."""
    criteria = []
    for number, (item, category) in enumerate(zip(excerpts, categories, strict=True), 1):
        source_page = pages[item.page - 1]
        if labelled:
            source_page = " ".join(source_page.split())
        if item.text not in source_page:
            raise AnalysisUnavailable("Candidate is not an exact source excerpt.")
        criteria.append({
            "id": f"C{number}", "page": item.page, "text": item.text, "category": category,
            "required_documents": lcd_candidates.documents(item), "supporting_pages": [], "any_of": [],
        })
    return criteria
