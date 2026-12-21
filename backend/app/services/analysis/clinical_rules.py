"""Validate clinical context before accepting support for an individual policy path."""

import re

from app.services.policies.search import Criterion, Passage, Policy, tokens
from .durations import NUMBER_WORDS
from .numeric_rules import count_supported

UNRESOLVED_CONFLICT = re.compile(
    r"\b(?:unreconciled|unresolved)\s+(?:notes?|reports?|accounts?|discrepanc(?:y|ies)|conflicts?)\b", re.I
)
OTHER_EPISODE = re.compile(r"\b(?:prior|previous|different|separate|unrelated) (?:episode|encounter)\b", re.I)
NEGATIVE = re.compile(r"\b(?:no|not|never|without|only|excludes?|denies|absent)\b", re.I)


def evaluate_support(
    policy: Policy, criterion: Criterion, path_text: str, body: str, model_result: str,
    passages: list[Passage],
) -> tuple[str, str]:
    """Return the validated status and the reason for changing it or seeking corroboration."""
    status = check_evidence(policy, criterion, body, model_result)
    if status == "met" and _conflicting_fusion_request(path_text, body, passages):
        status = "unclear"
    if status != model_result:
        return status, "evidence_conflict"
    if status != "met":
        return status, "unchanged"
    if criterion.any_of and _denied_finding(path_text, body, passages):
        return "not_met", "evidence_conflict"
    if not count_supported(path_text, body):
        return "unclear", "unsupported_count"
    if _missing_context(path_text, body):
        return "unclear", "weak_support"
    return status, _support_reason(path_text, body, bool(criterion.any_of))


def _denied_finding(path: str, body: str, passages: list[Passage]) -> bool:
    """Require a direct denial of the entire finding, with no competing mention."""
    rule = path.casefold().rstrip(".").removesuffix(" for the current episode")
    match = re.fullmatch(r"an? ([a-z-]+(?: [a-z-]+){1,9})", rule)
    if not match or NEGATIVE.search(rule) or re.search(r"\b(and|unless|if|except|with|from|of)\b", rule):
        return False
    finding = match[1]
    quote = body.casefold().rstrip(".")
    # Accept a standalone assertion or an explicit report following a separate observation.
    prefix = r"(?:(?:recorded |clinical )?observation )?"
    report = (r"(?:the (?:note|clinician) (?:documents [a-z -]+ and )?"
              r"(?:explicitly )?(?:states|reports|confirms) that )?")
    if not re.fullmatch(prefix + report + r"there is no " + re.escape(finding), quote):
        return False
    if re.search(r"\b(if|prior|previous|possible|uncertain|disputed|family|historical|not)\b", quote):
        return False
    noun = re.compile(r"\b" + re.escape(finding.split()[-1]) + r"s?\b", re.I)
    return sum(len(noun.findall(p.text)) for p in passages) == 1


def _conflicting_fusion_request(path_text: str, body: str, passages: list[Passage]) -> bool:
    """An inferred procedure cannot override an explicit denial elsewhere in the notes."""
    return (
        "expressly requests" in path_text.casefold()
        and _fusion_request(body.casefold())
        and any(re.search(r"\b(?:spinal )?fusion (?:was |is )?not requested\b", p.text, re.I) for p in passages)
    )


def _fusion_request(text: str) -> bool:
    """A proposed fusion at named adjacent vertebrae identifies spinal fusion."""
    return bool(re.fullmatch(
        r"(?:clinician request note |recorded observation )?(?:the )?surgeon's current request "
        r"specifies (?:spinal )?fusion at (?:l1-l2|l2-l3|l3-l4|l4-l5|l5-s1)\.?", text,
    ))


def check_evidence(policy: Policy, criterion: Criterion, excerpt: str, status: str) -> str:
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
