"""Read-only queue queries. All filters and counts use the caller's visible cases."""

from collections import Counter
from datetime import datetime, timedelta
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.copilot.queue_filters import (
    LABELS, SERVICES, URGENCIES, Clarify, case_filters, time_filters,
)
from app.agents.copilot.queue_plan import QueuePlan
from app.core.time import utc
from app.database.models import Case
from app.presenters import FINAL_STATUSES, case_summary
from app.services.auth import Principal
from app.services.cases.queue import visible_urgency


SORTS = {
    "deadline_asc": (Case.deadline_at.asc(), "Earliest deadlines first"),
    "deadline_desc": (Case.deadline_at.desc(), "Latest deadlines first"),
    "received_asc": (Case.received_at.asc(), "Oldest receipts first"),
    "received_desc": (Case.received_at.desc(), "Newest receipts first"),
}


def _remaining(delta):
    if delta <= timedelta(0):
        return "Overdue"
    minutes = ceil(delta.total_seconds() / 60)
    hours, minute = divmod(minutes, 60)
    if not hours:
        return f"{minute}m left"
    if hours < 24:
        return f"{hours}h {minute}m left"
    return f"{hours // 24}d {hours % 24}h left"


def _link(row, urgency, now, zone, show_received):
    summary = case_summary(row)
    ref = summary["case_number"]
    service = summary["service_code"]
    due = summary["due_at"]
    left = "Completed" if row.status in FINAL_STATUSES else _remaining(due - now)
    parts = [ref, SERVICES.get((service or "").upper(), service), URGENCIES.get(urgency), LABELS.get(row.status),
             left, f"Due {due.astimezone(zone):%Y-%m-%d %H:%M %Z}"]
    if show_received:
        parts.append(f"Received {summary['received_at'].astimezone(zone):%Y-%m-%d %H:%M %Z}")
    return {"id": row.id, "label": " · ".join(part for part in parts if part)}


def _groups(db, filters, key, zone, principal):
    if key == "day":
        if db.get_bind().dialect.name == "sqlite":
            # SQLite lacks IANA time zones. Stream only scoped receipt timestamps.
            query = select(Case.received_at).where(*filters).execution_options(yield_per=500)
            return Counter(str(utc(value).astimezone(zone).date()) for value in db.scalars(query))
        field = func.date(func.timezone(zone.key, Case.received_at))
    elif key == "urgency":
        field = visible_urgency(principal)
    elif key in {"service", "status"}:
        field = Case.status if key == "status" else func.upper(Case.service_code)
    else:
        raise Clarify("Please group by status, urgency, service or receipt day.")
    groups = Counter()
    for value, count in db.execute(select(field, func.count()).where(*filters).group_by(field)):
        if key == "service":
            label = SERVICES.get(value, "Other service codes" if value else "Service not recorded")
        elif key == "day":
            label = str(value)
        else:
            label = (URGENCIES if key == "urgency" else LABELS).get(value, "Other")
        groups[label] += count
    return groups


def _search(db, filters, plan, now, zone, principal):
    if plan.sort not in SORTS or not 1 <= plan.limit <= 50 or not 0 <= plan.offset < 2**63:
        raise Clarify("Choose a queue ordering and a page size from 1 to 50.")
    order, sort_label = SORTS[plan.sort]
    query = select(Case, func.count().over(), visible_urgency(principal)).where(*filters).order_by(
        order, Case.received_at, Case.id,
    )
    rows = db.execute(query.offset(plan.offset).limit(plan.limit)).all()
    if not rows:
        if not plan.offset:
            return 0, [], False, []
        total = db.scalar(select(func.count()).select_from(Case).where(*filters))
        return total, [], False, ["No more results."]
    total = rows[0][1]
    show_received = plan.sort.startswith("received") or plan.received != "any"
    links = [_link(row, urgency, now, zone, show_received) for row, _, urgency in rows]
    shown = plan.offset + len(links)
    return total, links, shown < total, [f"{sort_label}. Showing {plan.offset + 1}–{shown} of {total}."]


def execute(db: Session, principal: Principal, plan: QueuePlan, as_of: datetime) -> tuple[str, list[dict], bool]:
    """Scope the queue once, then list, count, group or compare the matching cases."""
    filters, details, status = case_filters(db, principal, plan)
    now = utc(as_of)
    zone, window, comparison = time_filters(plan, now, filters, details)

    links, more, lines = [], False, []
    if comparison is not None:
        current, previous, previous_dates = comparison
        total, before = db.execute(select(
            func.count().filter(current), func.count().filter(previous),
        ).where(*filters)).one()
        delta = total - before
        change = f"{delta / before:+.1%}" if before else "percentage change undefined from zero"
        lines.append(f"Received {previous_dates} · {before}. Change {delta:+d} ({change}).")
    elif plan.action == "group":
        groups = _groups(db, filters, plan.group_by, zone, principal)
        total = sum(groups.values())
        lines.append("By receipt day" if plan.group_by == "day" else f"By {plan.group_by}")
        for name, count in sorted(groups.items()):
            lines.append(f"{name} · {count} ({count / total:.1%})")
    elif plan.action == "count":
        total = db.scalar(select(func.count()).select_from(Case).where(*filters))
    elif plan.action == "search":
        total, links, more, lines = _search(db, filters, plan, now, zone, principal)
    else:
        raise Clarify("Please ask for a case list, count, breakdown or comparison.")

    urgency = "" if plan.urgency == "all" else plan.urgency
    heading = " ".join(filter(None, [str(total), status, urgency, "case" if total == 1 else "cases"])) + window
    stamp = f"As of {now.astimezone(zone):%Y-%m-%d %H:%M:%S} {zone.key}"
    return "\n".join([" · ".join([heading, *details]), *lines, stamp]), links, more
