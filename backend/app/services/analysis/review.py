"""Validate citations and compute review flags, missing items, and recommendations."""

import re
from collections import Counter

from app.services.policies.search import Passage, Policy, tokens
from .assessment import Findings, _paths
from .passages import _normalized

MIN_FIELD_CONFIDENCE = 0.82
UNRESOLVED_CONFLICT = re.compile(
    r"\b(?:unreconciled|unresolved)\s+(?:notes?|reports?|accounts?|discrepanc(?:y|ies)|conflicts?)\b", re.I
)
OTHER_EPISODE = re.compile(r"\b(?:prior|previous|different|separate|unrelated) (?:episode|encounter)\b", re.I)
NEGATIVE = re.compile(r"\b(?:no|not|never|without|only|excludes?|denies|absent)\b", re.I)
NUMBER_WORDS = "zero one two three four five six seven eight nine ten".split()
NUMBER = r"(?:\d{1,4}|" + "|".join(NUMBER_WORDS) + ")"
COUNT = re.compile(
    rf"(?<![\w.\-])(?P<number>{NUMBER})"
    r"[ -]+(?:(?:completed|qualifying|consecutive|separate) )?"
    r"(?P<unit>week|day|month|visit|measurement|session)s?\b", re.I,
)
VISIT_PAIR = re.compile(
    r"\b(?:initial|first) visit and (?:at |during )?(?:the |a )?(?:follow[ -]?up|second) visit\b", re.I,
)
VISIT_DAY = re.compile(r"\bday (\d+) (?:visit|review|appointment)\b", re.I)
UNCERTAIN_COUNT = re.compile(
    r"\b(?:less than|fewer than|under|planned|scheduled|pending|will be|up to|at most|nearly|almost)\b"
    rf"|\b{NUMBER}\s*(?:-|–|to\b)\s*{NUMBER}\b",
    re.I,
)


def _count_supported(rule: str, quote: str) -> bool:
    """Check comparable counts on this path only. Do not infer elapsed time from dates."""
    def value(match):
        number = match["number"].casefold()
        return int(number) if number.isdigit() else NUMBER_WORDS.index(number)

    # Retain corroboration for quantities outside the supported units.
    remaining = set(tokens(COUNT.sub(" ", rule)))
    other_numbers = {term for term in remaining if term.isdigit() or term in NUMBER_WORDS}
    if other_numbers and not other_numbers.issubset(tokens(quote)):
        return False
    for target in COUNT.finditer(rule):
        unit = target["unit"].casefold()
        required = value(target)
        # In "day 0 visit", zero is the day index, not a count of visits.
        evidence = VISIT_DAY.sub(" ", quote) if unit == "visit" else quote
        if unit == "measurement" and re.search(r"\bmeasurements?\b", quote, re.I):
            evidence = re.sub(r"\bresting observations?\b", "measurements", quote, flags=re.I)
        counts = [value(m) for m in COUNT.finditer(evidence) if m["unit"].casefold() == unit]
        if unit == "visit":
            if VISIT_PAIR.search(quote):
                counts.append(2)
            days = {int(day) for day in VISIT_DAY.findall(quote)}
            if days:
                counts.append(len(days))
        minimum = rule[:target.start()].casefold().endswith(("at least ", "minimum of "))
        if not counts or any(n < required if minimum else n != required for n in counts):
            return False
        if UNCERTAIN_COUNT.search(quote):
            return False
    return True


def _match_excerpt(passage: Passage, value: str | None) -> str | None:
    if value is None:
        return None
    excerpt = _normalized(value)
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


def _check_evidence(policy, criterion, excerpt, status):
    """Reject contradictions even when the model supplied an exact quotation."""
    if UNRESOLVED_CONFLICT.search(excerpt) or OTHER_EPISODE.search(excerpt):
        return "unclear"
    quote = excerpt.casefold()
    rule = criterion.text.casefold()
    if "expressly requests" in rule:
        if policy.title.casefold() not in quote:
            return "unclear"
        if re.search(r"\b(?:was |is )?not requested\b", quote):
            return "not_met"
        # A positive service label alone cannot establish an explicit negative.
        if status == "not_met" or not re.search(r"\brequest(?:ed|s)?\b", quote):
            return "unclear"
    elif rule.startswith("the submitted packet includes"):
        if not all(name.casefold() in quote for name in criterion.required_documents):
            return "unclear"
        if re.search(r"\b(?:explicitly excludes|does not include|not attached)\b", quote):
            return "not_met"
    return status


def _needs_corroboration(policy, criteria):
    """Escalate weak lexical support and ambiguous negation instead of suggesting approval."""
    for rule, item in zip(policy.criteria, criteria, strict=True):
        quote = item["citation"]["excerpt"]
        if NEGATIVE.search(quote):
            # Negation can refer to a different path in the same paragraph.
            sentences = re.split(r"(?<=[.!?])\s+", quote)
            if not any(
                len(set(tokens(path)) & set(tokens(sentence))) >= 3
                and not NEGATIVE.search(sentence)
                for path in rule.any_of for sentence in sentences
            ):
                return True
        terms = set(tokens(item["criterion_text"])) - {
            "note", "documents", "records", "clinician", "documented", "least", "completed",
            "current", "episode", "week", "weeks", "visit", "visits", "days", "months",
        }
        overlap = terms.intersection(tokens(quote))
        if not any(term not in NUMBER_WORDS and not term.isdigit() for term in overlap):
            return True
    return False


def _validate(policy: Policy, findings: Findings, evidence: list[list[Passage]]) -> list[dict]:
    counts = Counter(finding.criterion_id for finding in findings.findings)
    resolved = {finding.criterion_id: finding for finding in findings.findings
                if counts[finding.criterion_id] == 1}
    criteria = []
    for criterion, passages in zip(policy.criteria, evidence, strict=True):
        outcomes = []
        for path_id, path_text in _paths(criterion):
            finding = resolved.get(path_id)
            passage = next((p for p in passages if finding and p.key == finding.passage), None)
            excerpt = _match_excerpt(passage, finding.excerpt) if passage and finding else None
            if not excerpt:
                outcomes.append(("unclear", None))
            else:
                status = _check_evidence(policy, criterion, excerpt, finding.result)
                if status == "met" and not _count_supported(path_text, excerpt):
                    status = "unclear"
                outcomes.append((status, {"document_id": passage.document_id,
                                                 "page": passage.page, "excerpt": excerpt}))
        # Any verified path suffices. A negative requires evidence against every path.
        priority = {"met": 2, "unclear": 1, "not_met": 0}
        result, citation = max(outcomes, key=lambda pair: (priority[pair[0]], bool(pair[1])))
        criteria.append({
            "criterion_id": criterion.id,
            "criterion_text": criterion.text,
            "policy_page": criterion.page,
            "supporting_policy_pages": list(criterion.supporting_pages),
            "result": result,
            "citation": citation,
            "required_documents": list(criterion.required_documents),
        })
    return criteria


def _initial_review(
    case: dict, extracted: dict, pages: list[dict], review_flags: list[str], policy: Policy | None,
) -> dict:
    flags = set(review_flags)
    missing = set(case.get("missing_fields") or ())
    # This gap depends only on the current match, never an earlier analysis.
    missing.discard("applicable_policy")
    for field, data in extracted.items():
        if isinstance(data, dict):
            if data.get("value") is not None and float(data.get("confidence") or 0) >= MIN_FIELD_CONFIDENCE:
                missing.discard(field)
            elif data.get("value") is not None:
                flags.add("low_confidence_" + field)
        elif data not in (None, "", []):
            missing.discard(field)
    if not pages:
        missing.add("attachments")
    else:
        missing.discard("attachments")

    result = {
        "recommendation": "manual_review",
        "criteria": [],
        "policy": None,
        "extracted": extracted,
        "missing_fields": sorted(missing),
        "review_flags": sorted(flags),
        "pages": [
            {"document_id": page["document_id"], "page": page["page"], "text": page["text"][:3_000]}
            for page in pages[:64]
        ],
        "model_calls": 0,
    }
    if policy is None:
        result["missing_fields"] = sorted(missing | {"applicable_policy"})
        return result
    result["policy"] = {
        "id": policy.id, "version": policy.version, "plan_id": policy.plan_id,
        "path": policy.path, "title": policy.title, "source": policy.source,
    }
    if policy.source != "synthetic":
        # The demo covers selected indications only. A clinician must check the complete source.
        result["review_flags"].append("public_policy_review_required")
    return result


def _finalize_review(result: dict, policy: Policy, findings: Findings, evidence: list[list[Passage]]) -> dict:
    result["criteria"] = _validate(policy, findings, evidence)
    if (
        result["criteria"] and not result["review_flags"] and not result["missing_fields"]
        and all(item["result"] == "met" for item in result["criteria"])
    ):
        if _needs_corroboration(policy, result["criteria"]):
            result["review_flags"].append("clinical_corroboration_required")
        else:
            result["recommendation"] = "approve"
    missing = set(result["missing_fields"])
    for item in result["criteria"]:
        if item["result"] != "met" and item["criterion_text"].casefold().startswith("the submitted packet"):
            missing.update(item["required_documents"])
    result["missing_fields"] = sorted(missing)
    return result
