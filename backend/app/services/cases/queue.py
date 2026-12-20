"""Page a visibility-scoped queue, preserving the same masks used by the case presenter."""

from datetime import timedelta

from sqlalchemy import Select, case, func, literal, select, true
from sqlalchemy.orm import Session, load_only

from app.core.constants import FINAL_STATUSES
from app.database.models import Analysis, Case, Decision, Document, now
from app.presenters import display_external_id, redact
from app.presenters.fields import urgency_review
from app.services.analysis.review import field_threshold
from app.services.auth import Principal, active_users, demo_accounts_enabled
from app.services.policies.search import demo_titles


SERVICES = {f"SYN-SVC-{index:03}": name for index, name in enumerate(demo_titles(), 1)}


def visible_urgency(principal: Principal):
    """SQL counterpart of urgency_review for filters, aggregates and Copilot links."""
    scheduled = case((Case.urgency == "urgent", "expedited"), else_=Case.urgency)
    if principal.role == "provider":
        return scheduled
    reading = Analysis.result["extracted"]["urgency"]
    value = reading["value"].as_string()
    threshold = case(
        (value.in_(("urgent", "expedited")), field_threshold("urgency", "expedited")),
        else_=field_threshold("urgency", "standard"),
    )
    current = select(Analysis.id).where(
        Analysis.case_id == Case.id, Analysis.document_version == Case.document_version,
        func.coalesce(value, "") != "",
    ).correlate(Case)
    uncertain = current.where(func.coalesce(reading["confidence"].as_float(), 0) < threshold).exists()
    fax = select(Document.id).where(Document.case_id == Case.id, Document.kind == "fax").correlate(Case).exists()
    return case(
        (Case.urgency == "expedited", scheduled),
        (func.coalesce(Case.extracted["urgency"].as_string(), "") != "", scheduled),
        (uncertain | (fax & ~current.exists()), "unverified"),
        else_=scheduled,
    )


def _service_label(item: Case, code: str | None) -> str:
    if code:
        return SERVICES.get(code, code)
    if item.status in FINAL_STATUSES:
        return "Service not recorded"
    if item.status in {"received", "analyzing", "queued"}:
        return "Pending service extraction"
    return "Service identification required"


def _visible_keys(db: Session, query: Select, search: str,
                  sort: str | None, descending: bool) -> list[str]:
    # Raw external IDs and codes may contain masked identifiers. Neither search
    # counts nor ordering may reveal them. Stream only the projection inputs and
    # keep compact keys, not every case summary, for these display-only fields.
    if sort != "urgency":
        # Avoid loading correlated analysis and fax data for text-only searches.
        query = query.with_only_columns(Case, literal(None), literal(False))
    query = query.options(load_only(
        Case.id, Case.number, Case.status, Case.urgency, Case.extracted, Case.service_code,
        Case.external_id, Case.member_id, Case.provider_id, Case.received_at,
    )).execution_options(yield_per=128)
    matches = []
    for item, *_, reading, fax in db.execute(query):
        verification = urgency_review(item, reading, fax)
        key = verification or item.urgency
        if search or sort == "service":
            code = redact(item, item.service_code) if item.service_code else None
            label = _service_label(item, code)
            if search and not any(search in text.casefold() for text in (
                item.id, item.case_number, code, label, display_external_id(item),
            ) if text):
                continue
            if sort == "service":
                key = label
        matches.append((key, item.id))
    if sort in {"urgency", "service"}:
        matches.sort(key=lambda pair: pair[0].casefold(), reverse=descending)
    return [case_id for _, case_id in matches]


def already_signed(principal: Principal):
    return (Case.status == "awaiting_second_review") & select(Decision.id).where(
        Decision.case_id == Case.id, Decision.document_version == Case.document_version,
        Decision.reviewer_id == principal.account,
    ).exists()


def _actionable(principal: Principal) -> set[str]:
    statuses = {"needs_review"} if principal.role == "intake" else set()
    if principal.permits("review_documents"):
        statuses.update(("needs_review", "ready", "in_review"))
        if principal.permits("decide"):
            statuses.update(("awaiting_second_review", "pending_second_review"))
    return statuses


def _order(db: Session, query: Select, sort: str | None, descending: bool) -> Select:
    if sort in {None, "urgency", "service"}:
        return query
    if sort == "assignment":
        labels = {user.account: user.label for user in active_users(db)} if demo_accounts_enabled() else {}
        name = case(labels, value=Case.assigned_to, else_=Case.assigned_to) if labels else Case.assigned_to
        column = func.lower(func.coalesce(name, "Unassigned"))
    elif sort == "status":
        column = case((Case.status == "partially_approved", "partial"), else_=Case.status)
    else:
        column = Case.number if sort == "case" else Case.deadline_at
    return query.order_by(None).order_by(column.desc() if descending else column.asc(), Case.id)


def paginate(db: Session, principal: Principal, query: Select, *, page: int, size: int,
             search: str, urgency: str | None, status: str | None, actionable: bool,
             metric: str | None, sort: str | None, descending: bool):
    current = now()
    active = Case.status.not_in(FINAL_STATUSES)
    metrics = {
        "open": active,
        "expedited": active & Case.urgency.in_(("expedited", "urgent")),
        "overdue": active & (Case.deadline_at <= current),
        "upcoming": active & (Case.deadline_at > current) & (Case.deadline_at <= current + timedelta(days=1)),
        "needs_review": Case.status == "needs_review",
    }
    predicate = metrics[metric] if metric else true()
    if urgency:
        predicate &= visible_urgency(principal) == urgency
    if status:
        aliases = ("partial", "partially_approved") if status == "partial" else (status,)
        predicate &= Case.status.in_(aliases)
    if actionable:
        predicate &= Case.status.in_(_actionable(principal))
        if principal.permits("decide"):
            predicate &= ~already_signed(principal)

    # Counts and status options respect provider, assignment and inbox scope,
    # but precede toolbar filters. Grouping avoids loading every case for cards.
    counts = query.order_by(None).with_only_columns(
        Case.status, func.count(), func.count().filter(predicate),
        *(func.count().filter(condition) for condition in metrics.values()),
    ).group_by(Case.status)
    totals = dict.fromkeys(metrics, 0)
    statuses = set()
    unfiltered = total = 0
    for raw_status, count, filtered, *values in db.execute(counts):
        statuses.add("partial" if raw_status == "partially_approved" else raw_status)
        unfiltered += count
        total += filtered
        for name, value in zip(metrics, values):
            totals[name] += value

    query = _order(db, query.where(predicate), sort, descending)
    keys = None
    if search or sort in {"service", "urgency"}:
        keys = _visible_keys(db, query, search, sort, descending)
        total = len(keys)
    page = min(page, max(1, (total + size - 1) // size))
    offset = (page - 1) * size
    # Include one neighbour on each side for cross-page case navigation.
    start = max(0, offset - 1)
    end = offset + size + 1
    if keys is None:
        rows = db.execute(query.offset(start).limit(end - start)).all()
    else:
        window = keys[start:end]
        by_id = {row[0].id: row for row in db.execute(query.where(Case.id.in_(window)))}
        rows = [by_id[key] for key in window if key in by_id]
    previous = rows.pop(0)[0].id if offset and rows else None
    following = rows.pop()[0].id if len(rows) > size else None
    return rows, {
        "page": page, "page_size": size, "total": total, "unfiltered_total": unfiltered,
        "metrics": totals, "statuses": sorted(statuses), "previous_id": previous, "next_id": following,
    }
