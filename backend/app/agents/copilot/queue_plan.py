"""Validated queue query state, separate from model-proposed changes."""

from datetime import date
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Deadline(Strict):
    op: Literal["any", "display", "within", "lt", "gt", "overdue", "overdue_by",
                "risk", "today", "tomorrow", "between", "date"] = "any"
    value: int = Field(default=0, ge=0, strict=True)
    upper: int = Field(default=0, ge=0, strict=True)
    unit: Literal["day", "hour", "minute"] = "day"
    date: str = Field(default="", max_length=10)

    @model_validator(mode="after")
    def validate_window(self):
        scale = {"day": 1, "hour": 24, "minute": 1440}[self.unit]
        if max(self.value, self.upper) > 3660 * scale:
            raise ValueError("Deadline out of range")
        if self.op in {"display", "within", "lt", "overdue_by"} and not self.value:
            raise ValueError("Duration required")
        if self.op == "between" and self.upper <= self.value:
            raise ValueError("Invalid deadline range")
        if self.op == "date" and not self.date:
            raise ValueError("Date required")
        return self


Status = Literal["open", "all", "closed", "received", "analyzing", "needs_review", "ready", "in_review",
                 "pended_info", "awaiting_second_review", "approved", "denied", "partially_approved", "withdrawn"]
Urgency = Literal["all", "expedited", "standard", "unverified"]
Documents = Literal["all", "no_attachment", "requested_pdf", "clinical_gap"]
Received = Literal["any", "today", "yesterday", "this_week", "last_week", "this_month",
                   "last_month", "last_days", "range"]
Grouping = Literal["status", "urgency", "service", "day"]
Sort = Literal["deadline_asc", "deadline_desc", "received_asc", "received_desc"]


class QueuePlan(Strict):
    action: Literal["search", "count", "group", "compare"] = "search"
    status: Status = "open"
    urgency: Urgency = "all"
    service: str = Field(default="", max_length=64)
    documents: Documents = "all"
    deadline: Deadline = Field(default_factory=Deadline)
    received: Received = "any"
    days: int = Field(default=0, ge=0, le=3660, strict=True)
    start: str = Field(default="", max_length=10)
    end: str = Field(default="", max_length=10)
    group_by: Grouping = "status"
    sort: Sort = "deadline_asc"
    limit: int = Field(default=10, ge=1, le=50, strict=True)
    offset: int = Field(default=0, ge=0, strict=True)
    timezone: str = Field(default="UTC", max_length=64)

    @model_validator(mode="after")
    def validate_received(self):
        if self.deadline.op == "date":
            date.fromisoformat(self.deadline.date)
        if self.received == "last_days" and not self.days:
            raise ValueError("Days required")
        if self.received == "range" and date.fromisoformat(self.start) > date.fromisoformat(self.end):
            raise ValueError("Invalid date range")
        return self


class Change(Strict):
    """Only requested changes. Null means leave that field untouched."""
    tool_names: ClassVar[dict[str, str]] = {
        "search": "search_cases", "count": "count_cases", "group": "group_cases",
        "compare": "compare_receipts", "next": "next_page", "clarify": "clarify",
        "unsupported": "unsupported",
    }
    action: Literal["search", "count", "group", "compare", "next", "clarify", "unsupported"]
    follow_up: bool
    status: Status | None = None
    urgency: Urgency | None = None
    service: str | None = Field(default=None, max_length=64)
    documents: Documents | None = None
    deadline: Deadline | None = None
    received: Received | None = None
    days: int | None = None
    start: str | None = None
    end: str | None = None
    group_by: Grouping | None = None
    sort: Sort | None = None
    limit: int | None = None
