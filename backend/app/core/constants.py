"""Case review outcomes and deadlines."""

FINAL_STATUSES = frozenset({"approved", "denied", "partially_approved"})
REVIEW_OUTCOMES = FINAL_STATUSES
URGENCY_HOURS = {"standard": 168, "expedited": 72}
