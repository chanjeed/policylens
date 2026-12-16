"""Case review outcomes and deadlines."""

REVIEW_OUTCOMES = frozenset({"approved", "denied", "partially_approved"})
FINAL_STATUSES = REVIEW_OUTCOMES | {"partial", "withdrawn"}
URGENCY_HOURS = {"standard": 168, "expedited": 72}
