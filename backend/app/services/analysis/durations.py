"""Conservative checks on numeric evidence for a single policy path."""

import re

NUMBER_WORDS = "zero one two three four five six seven eight nine ten".split()
NUMBER = r"(?:\d{1,4}|" + "|".join(NUMBER_WORDS) + ")"
COUNT = re.compile(
    rf"(?<![\w.\-])(?P<number>{NUMBER})"
    r"[ -]+(?:(?:completed|qualifying|consecutive|separate) )?"
    r"(?P<unit>week|day|month|visit|measurement|session)s?\b", re.I,
)
UNCERTAIN_COUNT = re.compile(
    r"\b(?:less than|fewer than|under|planned|scheduled|pending|will be|up to|at most|nearly|almost)\b"
    rf"|\b{NUMBER}\s*(?:-|–|to\b)\s*{NUMBER}\b",
    re.I,
)
_UNCERTAIN_DURATION = re.compile(
    r"\b(?:about|approx(?:imately)?|around|estimated|roughly|proposed|recommended|prescribed|"
    r"plan(?:s|ning)?|future|will|should|expected|remaining|ago|prior|previous|historical|"
    r"other|another|different|separate|unknown|unclear|unconfirmed|unverified|conflicting|"
    r"disputed|unresolved|incomplete|denies|never|without|not|no|before|after|within|"
    r"between|every|per|contralateral|historically|history|unaffected|unrelated)\b"
    r"|[~≈<>/]|n't\b"
)
_SIDE = re.compile(r"\b(left|right)\b")


def _knee_scope(text: str) -> str | None:
    """Discard only a separately labelled, unambiguously opposite knee."""
    if not _SIDE.search(text):
        return text if "knee" in text else None
    sides = re.findall(r"\baffected (left|right) knee\b", text)
    if len(sides) != 1:
        return None
    affected, = sides
    target = None
    for clause in re.split(r"[.;]\s+", text):
        named = _SIDE.findall(clause)
        if len(named) != 1 or f"{named[0]} knee" not in clause:
            return None
        if named[0] == affected:
            if target is not None:
                return None
            target = clause
    return target


def _days(match: re.Match) -> int:
    value = match["number"]
    count = int(value) if value.isdigit() else NUMBER_WORDS.index(value)
    return count * (7 if match["unit"] == "week" else 1)


def duration_supported(rule: str, quote: str) -> bool | None:
    """Return None for other quantities, False for ambiguous duration evidence."""
    rule = rule.casefold()
    targets = list(COUNT.finditer(rule))
    if not any(t["unit"] in ("week", "day") for t in targets):
        return None
    # Do not lose an additional constraint while converting one duration.
    if len(targets) != 1 or re.search(rf"\b{NUMBER}\b", COUNT.sub("", rule)):
        return False
    target, = targets
    text = quote.casefold().strip()
    if "conservative care" in rule:
        # Negation of the alternative pathway says nothing about elapsed care.
        text = re.sub(r"\.\s+no (?:new or progressive )?motor deficit\.?$", ".", text)
    if UNCERTAIN_COUNT.search(text) or _UNCERTAIN_DURATION.search(text):
        return False
    if "affected knee" in rule:
        text = _knee_scope(text)
        if not text:
            return False
    evidence = list(COUNT.finditer(text))
    if len(evidence) != 1 or evidence[0]["unit"] not in ("day", "week"):
        return False
    measured, = evidence
    # Require the relevant treatment and its duration in the same statement.
    statement = next(part for part in re.split(r"[.;]\s+", text) if COUNT.search(part))
    # Multiple clauses can attach a valid duration to the wrong intervention.
    if re.search(r"\b(?:and|or|but|while|although|whereas|instead)\b|,", statement):
        return False
    if "conservative care" in rule and not re.search(r"\bconservative care\b", statement):
        return False
    if "affected knee" in rule and not re.search(r"\bknee\b", statement):
        return False
    if "nonsurgical" in rule and not re.search(r"\bnon-?surgical(?:ly)?\b", statement):
        return False
    if "completed" in rule and not re.search(
        r"\b(?:completed|lasted|continued|ran|received|underwent|managed)\b", statement
    ):
        return False
    observed, required = _days(measured), _days(target)
    if rule[:target.start()].endswith(("at least ", "minimum of ")):
        return observed >= required
    return observed == required
