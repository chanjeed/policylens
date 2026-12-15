"""Compare stated quantities and durations using the units in each policy path."""

import re

from app.services.policies.search import tokens
from .durations import COUNT, NUMBER_WORDS, UNCERTAIN_COUNT, duration_supported

VISIT_PAIR = re.compile(
    r"\b(?:initial|first) visit and (?:at |during )?(?:the |a )?(?:follow[ -]?up|second) visit\b", re.I,
)
VISIT_DAY = re.compile(r"\bday (\d+) (?:visit|review|appointment)\b", re.I)


def count_supported(rule: str, quote: str) -> bool:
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
