"""Validate citations and compute review flags, missing items, and recommendations."""

import re
from collections import Counter

from app.services.policies.search import Passage, Policy, tokens
from .assessment import Findings, _paths
from .durations import COUNT, NUMBER_WORDS, UNCERTAIN_COUNT, duration_supported
from .passages import _normalized

MIN_FIELD_CONFIDENCE = 0.82
# PDF extraction can place the synthetic page footer before the first paragraph.
PAGE_MARKER = re.compile(r"^PolicyLens \| Synthetic evaluation material Page \d+(?:\s+|$)", re.I)
UNRESOLVED_CONFLICT = re.compile(
    r"\b(?:unreconciled|unresolved)\s+(?:notes?|reports?|accounts?|discrepanc(?:y|ies)|conflicts?)\b", re.I
)
OTHER_EPISODE = re.compile(r"\b(?:prior|previous|different|separate|unrelated) (?:episode|encounter)\b", re.I)
NEGATIVE = re.compile(r"\b(?:no|not|never|without|only|excludes?|denies|absent)\b", re.I)
VISIT_PAIR = re.compile(
    r"\b(?:initial|first) visit and (?:at |during )?(?:the |a )?(?:follow[ -]?up|second) visit\b", re.I,
)
VISIT_DAY = re.compile(r"\bday (\d+) (?:visit|review|appointment)\b", re.I)


def _count_supported(rule: str, quote: str) -> bool:
    """Check comparable counts on this path only. Do not infer elapsed time from dates."""
    duration = duration_supported(rule, quote)
    if duration is not None:
        return duration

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


def _fusion_request(text: str) -> bool:
    """A proposed fusion at named adjacent vertebrae identifies spinal fusion."""
    return bool(re.fullmatch(
        r"(?:clinician request note |recorded observation )?(?:the )?surgeon's current request "
        r"specifies (?:spinal )?fusion at (?:l1-l2|l2-l3|l3-l4|l4-l5|l5-s1)\.?", text,
    ))


def _check_evidence(policy, criterion, excerpt, status):
    """Reject contradictions even when the model supplied an exact quotation."""
    if (UNRESOLVED_CONFLICT.search(excerpt) or OTHER_EPISODE.search(excerpt)
            or re.search(r"\b(?:another|other|different|wrong) patient\b", excerpt, re.I)):
        return "unclear"
    quote = excerpt.casefold()
    rule = criterion.text.casefold()
    if "expressly requests" in rule:
        if policy.title.casefold() not in quote and not (
            policy.title.casefold() == "spinal fusion" and _fusion_request(quote)
        ):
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


def _explicit_device_difficulty(rule: str, quote: str) -> bool:
    """A negated ability can affirm difficulty. Reject additional clauses or qualifiers."""
    return bool(
        re.fullmatch(
            r"(?:the note documents )?difficulty using an existing handheld device after observed instruction\.?",
            rule, re.I,
        )
        and re.fullmatch(
            r"(?:(?:recorded |clinical )?observation:? )?"
            r"(?:(?:observed|supervised) instruction was completed and |"
            r"after completing (?:observed|supervised) instruction, )"
            r"the patient (?:still )?could not (?:use the handheld device reliably|"
            r"reliably (?:use|demonstrate use of) the handheld device)\.?",
            quote, re.I,
        )
    )


def _explicit_equivalent(rule: str, quote: str) -> bool:
    """Recognize bounded statements only. Extra qualifiers need independent review."""
    text = re.sub(r"^(?:recorded observation|clinical observation|clinician request note)\s+", "",
                  quote.casefold()).rstrip(".")
    rule = rule.removeprefix("the note documents ").rstrip(".")
    if rule in {"a proposed spinal level for the procedure", "the clinician's note expressly requests spinal fusion"}:
        return _fusion_request(text)
    if rule == "a seating problem that persists with the current cushion":
        return bool(re.fullmatch(
            r"(?:the )?current cushion (?:does not|cannot) (?:prevent|correct|resolve) "
            r"(?:the )?(?:documented )?(?:lateral leaning|sliding forward)", text,
        ))
    if rule == "a vision-related limitation in a daily activity":
        return bool(re.fullmatch(
            r"(?:glare|blurred vision|double vision) (?:impairs|prevents|limits) "
            r"(?:(?:night|daytime) driving|reading|walking)(?:, although daytime driving remains safe)?",
            text,
        ))
    return False


def _missing_context(rule: str, quote: str) -> bool:
    """A service title cannot supply a missing study type or anatomical site."""
    rule = rule.casefold()
    if "completed sleep study" in rule:
        return not re.search(r"\b(?:sleep[ -](?:study|test(?:ing)?)|polysomnogra(?:m|phy)|PSG|HSAT)\b", quote, re.I)
    if "shoulder functional limitation" in rule:
        return not re.search(r"\b(?:shoulders?|glenohumeral)\b", quote, re.I)
    if "limb measurements" in rule:
        return not re.search(
            r"\b(?:limbs?|extremit(?:y|ies)|arms?|forearms?|wrists?|hands?|legs?|thighs?|knees?|"
            r"calf|calves|ankles?|foot|feet)\b", quote, re.I,
        )
    return False


def _support_reason(rule: str, quote: str, alternative: bool) -> str:
    """Check only the selected path. Never borrow support from a sibling path."""
    rule = rule.casefold()
    if re.search(r"\b(?:unknown|unconfirmed|uncertain|pending|yet to be assessed|"
                 r"cannot be confirmed|unverified|unresolved|unreconciled)\b", quote, re.I):
        return "weak_support"
    if "leg pain radiating below the knee" in rule:
        # Numbness in the toes cannot establish the distribution of pain.
        if not re.search(r"\bpain\b[^.!?;]*\b(?:radiat\w*|extend\w*|travel\w*)\b"
                         r"[^.!?;]*\b(?:below the knee|calf|ankle|foot|toes)\b", quote, re.I):
            return "weak_support"
    if _explicit_equivalent(rule, quote) or _explicit_device_difficulty(rule, quote):
        return "unchanged"
    if alternative and "new or progressive motor deficit" in rule:
        # A short treatment course has no bearing on a documented motor deficit.
        text = re.sub(r"^(?:recorded observation|clinical observation)\s+", "", quote.casefold())
        text = re.sub(r"^only (?:\d+|one|two|three|four|five) weeks? of conservative care"
                      r"(?: this episode)?,? but ", "", text)
        if not re.search(r"\b(?:new|progressive) motor deficit\b", text):
            return "weak_support"
        quote = re.sub(r"\s+no conservative care has been completed for this episode\.$", "", text)
    elif alternative and "conservative care" in rule:
        quote = re.sub(r"\s+no (?:new or progressive )?motor deficit\.$", "", quote, flags=re.I)
    if NEGATIVE.search(quote) or re.search(r"\b(?:denied|neither|nor)\b|n't\b", quote, re.I):
        return "ambiguous_negation"
    terms = set(tokens(rule)) - {
        "note", "documents", "records", "clinician", "documented", "least", "completed",
        "current", "episode", "week", "weeks", "visit", "visits", "days", "months",
    }
    overlap = terms.intersection(tokens(quote))
    if not any(term not in NUMBER_WORDS and not term.isdigit() for term in overlap):
        return "weak_support"
    return "unchanged"


def _validate(
    policy: Policy, findings: Findings, evidence: list[list[Passage]],
    decision_trace: list[dict] | None = None, corroboration: set[str] | None = None,
) -> list[dict]:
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
            # Keep the verified original for citation and use the body for all checks.
            body = PAGE_MARKER.sub("", excerpt or "")
            citation = None
            reason = "unchanged"
            if not finding:
                status = "unclear"
                reason = "duplicate_finding" if counts[path_id] else "missing_finding"
            elif len(body) < 12:
                status, reason = "unclear", "invalid_citation"
            else:
                status = _check_evidence(policy, criterion, body, finding.result)
                # A procedure inferred from its level cannot override a conflicting
                # explicit denial elsewhere in the retrieved request notes.
                if (status == "met" and "expressly requests" in path_text.casefold()
                        and _fusion_request(body.casefold())
                        and any(re.search(r"\b(?:spinal )?fusion (?:was |is )?not requested\b",
                                          p.text, re.I) for p in passages)):
                    status = "unclear"
                if status != finding.result:
                    reason = "evidence_conflict"
                elif status == "met" and not _count_supported(path_text, body):
                    status, reason = "unclear", "unsupported_count"
                elif status == "met" and _missing_context(path_text, body):
                    status, reason = "unclear", "weak_support"
                elif status == "met":
                    reason = _support_reason(path_text, body, bool(criterion.any_of))
                citation = {"document_id": passage.document_id, "page": passage.page, "excerpt": excerpt}
            outcomes.append((status, citation, reason))
            if decision_trace is not None:
                decision_trace.append({
                    "criterion_id": criterion.id, "path_id": path_id,
                    "model_result": finding.result if finding else None,
                    "validated_result": status, "reason": reason,
                })
        # Any verified path suffices. A negative requires evidence against every path.
        priority = {"met": 2, "unclear": 1, "not_met": 0}
        result, citation, reason = max(
            outcomes, key=lambda item: (priority[item[0]], item[2] == "unchanged", bool(item[1]))
        )
        if result == "met" and reason != "unchanged" and corroboration is not None:
            corroboration.add(criterion.id)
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


def _finalize_review(
    result: dict, policy: Policy, findings: Findings, evidence: list[list[Passage]],
    decision_trace: list[dict] | None = None,
) -> dict:
    corroboration = set()
    result["criteria"] = _validate(policy, findings, evidence, decision_trace, corroboration)
    if (
        result["criteria"] and not result["review_flags"] and not result["missing_fields"]
        and all(item["result"] == "met" for item in result["criteria"])
    ):
        if corroboration:
            result["review_flags"].append("clinical_corroboration_required")
        else:
            result["recommendation"] = "approve"
    missing = set(result["missing_fields"])
    for item in result["criteria"]:
        if item["result"] != "met" and item["criterion_text"].casefold().startswith("the submitted packet"):
            missing.update(item["required_documents"])
    result["missing_fields"] = sorted(missing)
    return result
