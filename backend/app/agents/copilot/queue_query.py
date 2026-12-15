"""Read-only queue queries. All filters and counts use the caller's visible cases."""

from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from math import ceil
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import JSON, and_, column, func, select
from sqlalchemy.orm import Session

from app.agents.copilot.queue_plan import QueuePlan
from app.core.time import utc
from app.database.models import Analysis, Case, Document, InformationRequest
from app.presenters import FINAL_STATUSES, case_summary
from app.services.auth import Principal
from app.services.policies.search import demo_titles


class Clarify(ValueError):
    """Safe explanation for a request that cannot be answered as given."""


SERVICES = {f"SYN-SVC-{i:03}": title for i, title in enumerate(demo_titles(), 1)}
LABELS = {
    "received": "Received", "queued": "Queued", "analyzing": "Analyzing",
    "pended_info": "Awaiting information", "needs_review": "Manual review required",
    "ready": "AI recommends approval", "in_review": "In review",
    "awaiting_second_review": "Second review", "pending_second_review": "Second review",
    "approved": "Approved", "denied": "Denied", "withdrawn": "Withdrawn",
    "partial": "Partially approved", "partially_approved": "Partially approved",
}
URGENCIES = {"standard": "Standard", "expedited": "Expedited", "urgent": "Expedited"}
DAY = timedelta(days=1)
MINUTES = {"day": 1440, "hour": 60, "minute": 1}
SORTS = {
    "deadline_asc": (Case.deadline_at.asc(), "Earliest deadlines first"),
    "deadline_desc": (Case.deadline_at.desc(), "Latest deadlines first"),
    "received_asc": (Case.received_at.asc(), "Oldest receipts first"),
    "received_desc": (Case.received_at.desc(), "Newest receipts first"),
}


def _service(term):
    key = " ".join(term.split()).casefold()
    codes = [code for code, title in SERVICES.items()
             if key in (title.casefold(), code.casefold()) or (key == "mri" and title.endswith(" MRI"))]
    if codes:
        return func.upper(Case.service_code).in_(codes), " or ".join(SERVICES[code] for code in codes)
    if re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", key) and (
        term.isupper() or re.search(r"[0-9._-]", key)
    ):
        return func.upper(Case.service_code) == key.upper(), f"service code {key.upper()}"
    raise Clarify("Please specify a service title or an exact procedure code.")


def _documents(db, principal, kind):
    if kind == "requested_pdf":
        outstanding = select(InformationRequest.id).where(
            InformationRequest.case_id == Case.id,
            InformationRequest.document_version == Case.document_version,
            InformationRequest.sent_at.is_not(None), InformationRequest.answered_at.is_(None),
            InformationRequest.requires_pdf.is_(True), InformationRequest.document_id.is_(None),
        ).exists()
        return and_(Case.status == "pended_info", outstanding), "awaiting a requested PDF"
    if kind == "no_attachment" and principal.role != "provider":
        # Attachments are cumulative across document versions.
        return ~select(Document.id).where(Document.case_id == Case.id).exists(), "no attachment"
    if (kind != "clinical_gap" or principal.role not in {"nurse", "physician"}
            or not principal.permits("review_documents")):
        raise Clarify("That document filter is unavailable for your role.")

    # Match uncited, unclear criteria with named requirements. EXISTS counts a
    # case once even if several criteria are missing evidence.
    expand = func.json_array_elements if db.get_bind().dialect.name == "postgresql" else func.json_each
    items = expand(Analysis.result["criteria"]).table_valued(column("value", JSON), joins_implicitly=True)
    item = items.c.value
    gap = select(Analysis.id).select_from(Analysis, items).where(
        Analysis.case_id == Case.id, Analysis.document_version == Case.document_version,
        func.coalesce(item["status"].as_string(), item["result"].as_string()) == "unclear",
        item["citation"].as_string().is_(None), item["citations"][0].as_string().is_(None),
        func.trim(item["required_documents"][0].as_string()) != "",
    ).exists()
    return gap, "unclear clinical criteria with required documents and no cited evidence"


def _period(plan, today):
    """Return local [start, end) dates and the previous period's start."""
    kind = plan.received
    if kind == "any":
        if plan.action == "compare":
            raise Clarify("Which receipt period should I compare with its preceding period?")
        return None
    if kind in {"this_month", "last_month"}:
        start = today.replace(day=1)
        if kind == "last_month":
            start = (start - DAY).replace(day=1)
        end = (start + 31 * DAY).replace(day=1)
        return start, end, (start - DAY).replace(day=1)
    if kind in {"this_week", "last_week"}:
        start = today - (today.weekday() + (7 if kind == "last_week" else 0)) * DAY
        end = start + 7 * DAY
    elif kind in {"today", "yesterday"}:
        start = today if kind == "today" else today - DAY
        end = start + DAY
    elif kind == "last_days" and plan.days > 0:
        end = today + DAY
        start = end - plan.days * DAY
    elif kind == "range":
        start, end = date.fromisoformat(plan.start), date.fromisoformat(plan.end) + DAY
        if end <= start:
            raise Clarify("Please put the earlier receipt date first.")
    else:
        raise Clarify("Please specify a receipt date or range.")
    return start, end, start - (end - start)


def _dates(field, start, end, zone):
    lower, upper = (datetime.combine(day, time.min, zone).astimezone(UTC) for day in (start, end))
    label = str(start) if end == start + DAY else f"{start} through {end - DAY}"
    return and_(field >= lower, field < upper), label


def _deadline(deadline, now, zone):
    due = Case.deadline_at
    op = deadline.op
    if op in {"today", "tomorrow", "date"}:
        day = date.fromisoformat(deadline.date) if op == "date" else now.astimezone(zone).date()
        if op == "tomorrow":
            day += DAY
        predicate, label = _dates(due, day, day + DAY, zone)
        return predicate, f"due on {label}"
    if op == "overdue":
        return due <= now, "overdue"
    if op == "risk":
        return due <= now + DAY, "overdue or due within 24 hours"
    unit, n = deadline.unit, deadline.value
    if unit not in MINUTES or n < 0 or (n == 0 and op not in {"between", "gt"}):
        raise Clarify("Please specify a positive deadline interval in days, hours or minutes.")
    span = timedelta(minutes=MINUTES[unit])
    interval = f"{n} {unit}{'s' if n != 1 else ''}"
    if op == "display":
        # Invert remaining()'s ceil(minutes), then floor(hours/days).
        if (unit == "hour" and n >= 24) or (unit == "minute" and n >= 60):
            raise Clarify("Use the queue's displayed units of days, hours or minutes.")
        base = now - timedelta(minutes=1)
        return and_(due > base + n * span, due <= base + (n + 1) * span), f"showing {n}{unit[0]} left"
    if op == "within":
        return and_(due > now, due <= now + n * span), f"due within {interval}"
    if op == "lt":
        return and_(due > now, due < now + n * span), f"due in less than {interval}"
    if op == "gt":
        return due > now + n * span, f"due in more than {interval}"
    if op == "overdue_by":
        return due <= now - n * span, f"overdue by at least {interval}"
    if op == "between" and deadline.upper > n:
        lower = due >= now + n * span if n else due > now
        return and_(lower, due <= now + deadline.upper * span), f"due in {n}–{deadline.upper} {unit}s"
    raise Clarify("Please specify a deadline interval with the shorter duration first.")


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


def _link(row, now, zone, show_received):
    summary = case_summary(row)
    ref = summary["external_id"] or row.id
    if len(ref) > 18:
        ref = "#" + ref[-8:].upper()
    service = summary["service_code"]
    due = summary["due_at"]
    left = "Completed" if row.status in FINAL_STATUSES else _remaining(due - now)
    parts = [ref, SERVICES.get((service or "").upper(), service), URGENCIES.get(row.urgency), LABELS.get(row.status),
             left, f"Due {due.astimezone(zone):%Y-%m-%d %H:%M %Z}"]
    if show_received:
        parts.append(f"Received {summary['received_at'].astimezone(zone):%Y-%m-%d %H:%M %Z}")
    return {"id": row.id, "label": " · ".join(part for part in parts if part)}


def _groups(db, filters, key, zone):
    if key == "day":
        if db.get_bind().dialect.name == "sqlite":
            # SQLite lacks IANA time zones. Stream only scoped receipt timestamps.
            query = select(Case.received_at).where(*filters).execution_options(yield_per=500)
            return Counter(str(utc(value).astimezone(zone).date()) for value in db.scalars(query))
        field = func.date(func.timezone(zone.key, Case.received_at))
    elif key in {"urgency", "service", "status"}:
        field = {"status": Case.status, "urgency": Case.urgency, "service": func.upper(Case.service_code)}[key]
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


def _filters(db, principal, plan):
    if principal.role not in {"provider", "intake", "physician", "nurse"} or (
        principal.role == "provider" and not principal.provider_id
    ):
        raise Clarify("This account cannot view the case queue.")
    filters, details = [Case.merged_into.is_(None)], []
    if principal.provider_id:
        filters.append(Case.provider_id == principal.provider_id)
    status = plan.status
    if plan.deadline.op not in {"any", "today", "tomorrow", "date"}:
        if status == "closed" or status in FINAL_STATUSES:
            raise Clarify("Completed cases have no remaining time. Try a calendar deadline date.")
        if status == "all":
            status = "open"
    if status in {"open", "closed"}:
        filters.append(Case.status.not_in(FINAL_STATUSES) if status == "open" else Case.status.in_(FINAL_STATUSES))
    elif status in LABELS:
        filters.append(Case.status.in_([code for code, label in LABELS.items() if label == LABELS[status]]))
        details.append(LABELS[status])
    elif status == "all":
        details.append("across all statuses")
    else:
        raise Clarify("Please specify a queue status.")
    if plan.urgency != "all":
        if plan.urgency not in URGENCIES:
            raise Clarify("Choose standard or expedited urgency.")
        urgency = URGENCIES[plan.urgency]
        filters.append(Case.urgency.in_([code for code, label in URGENCIES.items() if label == urgency]))
    if plan.service:
        predicate, label = _service(plan.service)
        filters.append(predicate)
        details.append(label)
    if plan.documents != "all":
        predicate, label = _documents(db, principal, plan.documents)
        filters.append(predicate)
        details.append(label)
    return filters, details, status if status in {"open", "closed"} else ""


def _search(db, filters, plan, now, zone):
    if plan.sort not in SORTS or not 1 <= plan.limit <= 50 or not 0 <= plan.offset < 2**63:
        raise Clarify("Choose a queue ordering and a page size from 1 to 50.")
    order, sort_label = SORTS[plan.sort]
    query = select(Case, func.count().over()).where(*filters).order_by(order, Case.received_at, Case.id)
    rows = db.execute(query.offset(plan.offset).limit(plan.limit)).all()
    if not rows:
        if not plan.offset:
            return 0, [], False, []
        total = db.scalar(select(func.count()).select_from(Case).where(*filters))
        return total, [], False, ["No more results."]
    total = rows[0][1]
    show_received = plan.sort.startswith("received") or plan.received != "any"
    links = [_link(row, now, zone, show_received) for row, _ in rows]
    shown = plan.offset + len(links)
    return total, links, shown < total, [f"{sort_label}. Showing {plan.offset + 1}–{shown} of {total}."]


def execute(db: Session, principal: Principal, plan: QueuePlan, as_of: datetime) -> tuple[str, list[dict], bool]:
    filters, details, status = _filters(db, principal, plan)
    now = utc(as_of)
    window = ""
    try:
        zone = ZoneInfo(plan.timezone)
        period = _period(plan, now.astimezone(zone).date())
        if plan.deadline.op != "any":
            predicate, label = _deadline(plan.deadline, now, zone)
            filters.append(predicate)
            window = " " + label
        if period:
            start, end, prior = period
            current, dates = _dates(Case.received_at, start, end, zone)
            details.append(f"received {dates}")
            if plan.action == "compare":
                previous, previous_dates = _dates(Case.received_at, prior, start, zone)
            else:
                filters.append(current)
    except Clarify:
        raise
    except (ValueError, OverflowError, ZoneInfoNotFoundError) as exc:
        raise Clarify("Please use valid calendar dates and an IANA time zone.") from exc

    links, more, lines = [], False, []
    if plan.action == "compare":
        total, before = db.execute(select(
            func.count().filter(current), func.count().filter(previous),
        ).where(*filters)).one()
        delta = total - before
        change = f"{delta / before:+.1%}" if before else "percentage change undefined from zero"
        lines.append(f"Received {previous_dates} · {before}. Change {delta:+d} ({change}).")
    elif plan.action == "group":
        groups = _groups(db, filters, plan.group_by, zone)
        total = sum(groups.values())
        lines.append("By receipt day" if plan.group_by == "day" else f"By {plan.group_by}")
        for name, count in sorted(groups.items()):
            lines.append(f"{name} · {count} ({count / total:.1%})")
    elif plan.action == "count":
        total = db.scalar(select(func.count()).select_from(Case).where(*filters))
    elif plan.action == "search":
        total, links, more, lines = _search(db, filters, plan, now, zone)
    else:
        raise Clarify("Please ask for a case list, count, breakdown or comparison.")

    urgency = "" if plan.urgency == "all" else plan.urgency
    heading = " ".join(filter(None, [str(total), status, urgency, "case" if total == 1 else "cases"])) + window
    stamp = f"As of {now.astimezone(zone):%Y-%m-%d %H:%M:%S} {zone.key}"
    return "\n".join([" · ".join([heading, *details]), *lines, stamp]), links, more
