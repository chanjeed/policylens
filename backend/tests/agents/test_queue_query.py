"""Queue answers use scoped, distinct cases and the same remaining time as the UI."""

from datetime import UTC, datetime, timedelta

import pytest

from app.agents.copilot.queue_plan import QueuePlan
from app.agents.copilot.queue_query import Clarify, execute
from app.database.models import Analysis, Case, Document, InformationRequest
from app.services.auth import get_principal, Principal


NOW = datetime(2026, 3, 8, 12, tzinfo=UTC)
DAY = timedelta(days=1)


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session


def add(db, key, *, due=NOW, received=NOW, provider="provider-demo", **kwargs):
    db.add(Case(id=key, provider_id=provider, deadline_at=due, received_at=received, **kwargs))


def ask(db, account="nurse", **filters):
    db.flush()
    return execute(db, get_principal(db, account), QueuePlan(**filters), NOW)


def ids(result):
    return [link["id"] for link in result[1]]


def test_unverified_urgency_in_search_count_and_groups(db):
    add(db, "pending")
    add(db, "possible")
    add(db, "confirmed", extracted={"urgency": "standard"})
    add(db, "standard")
    db.flush()
    for key in ("pending", "possible", "confirmed"):
        db.add(Document(case_id=key, kind="fax", version=1, filename="sample.pdf",
                        data=b"synthetic", sha256="a" * 64))
    for key in ("possible", "confirmed"):
        db.add(Analysis(case_id=key, document_version=1, result={
            "extracted": {"urgency": {"value": "expedited", "confidence": 0.83}},
        }))
    assert ids(ask(db, urgency="standard")) == ["confirmed", "standard"]
    result = ask(db, urgency="unverified")
    assert ids(result) == ["pending", "possible"]
    assert all("Unverified urgency" in link["label"] for link in result[1])
    assert "2 open standard cases" in ask(db, action="count", urgency="standard")[0]
    breakdown = ask(db, action="group", group_by="urgency")[0]
    assert "Unverified urgency · 2" in breakdown and "Standard · 2" in breakdown
    assert not ids(ask(db, account="provider", urgency="unverified"))
    assert len(ids(ask(db, account="provider", urgency="standard"))) == 4


def test_display_boundaries_and_exact_durations(db):
    for name, seconds in (("before", -60), ("rounded", -59), ("exact", 0),
                          ("last", 86340), ("after", 86341)):
        add(db, name, due=NOW + 6 * DAY + timedelta(seconds=seconds), service_code="SYN-SVC-001")
    add(db, "late", due=NOW - DAY)
    answer, links, more = ask(db, deadline={"op": "display", "value": 6})
    assert "3 open cases showing 6d" in answer and not more
    assert [row["id"] for row in links] == ["rounded", "exact", "last"]
    assert "6d 0h left" in links[0]["label"] and "6d 23h left" in links[-1]["label"]
    assert "Lumbar MRI" in links[0]["label"]
    assert ids(ask(db, deadline={"op": "within", "value": 6})) == ["before", "rounded", "exact"]
    assert ids(ask(db, deadline={"op": "lt", "value": 6})) == ["before", "rounded"]
    assert ids(ask(db, deadline={"op": "gt", "value": 6})) == ["last", "after"]
    assert ids(ask(db, deadline={"op": "between", "value": 6, "upper": 7})) == ["exact", "last", "after"]


def test_risk_and_subday_intervals(db):
    for minute in (-60, 0, 5, 6, 360, 410, 420, 1440, 1441):
        add(db, str(minute), due=NOW + timedelta(minutes=minute))
    assert ids(ask(db, deadline={"op": "risk"})) == ["-60", "0", "5", "6", "360", "410", "420", "1440"]
    assert ids(ask(db, deadline={"op": "overdue"})) == ["-60", "0"]
    assert ids(ask(db, deadline={"op": "overdue_by", "value": 1, "unit": "hour"})) == ["-60"]
    assert ids(ask(db, deadline={"op": "display", "value": 6, "unit": "hour"})) == ["360", "410"]
    assert ids(ask(db, deadline={"op": "display", "value": 6, "unit": "minute"})) == ["6"]


@pytest.mark.parametrize("unit,n,minutes", [("hour", 23, 1439), ("minute", 59, 59)])
def test_last_displayed_hour_and_minute(db, unit, n, minutes):
    last = NOW + timedelta(minutes=minutes)
    add(db, "last", due=last)
    add(db, "next", due=last + timedelta(seconds=1))
    assert ids(ask(db, deadline={"op": "display", "value": n, "unit": unit})) == ["last"]


def test_closed_aliases_and_remaining_time(db):
    for status in ("partial", "partially_approved", "withdrawn", "received"):
        add(db, status, status=status, due=NOW + 6 * DAY)
    assert ids(ask(db, status="closed")) == ["partial", "partially_approved", "withdrawn"]
    assert ids(ask(db, status="partially_approved")) == ["partial", "partially_approved"]
    assert ids(ask(db, status="all", deadline={"op": "display", "value": 6})) == ["received"]
    assert ids(ask(db)) == ["received"]


def test_scoped_totals_before_pagination_and_masked_references(db):
    for number in range(103):
        add(db, f"ref-{number:03}", urgency="expedited", member_id="SYN-HIDDEN",
            external_id="SYN-HIDDEN" if number == 100 else None)
    add(db, "merged", merged_into="ref-100")
    add(db, "other", provider="provider-other")
    add(db, "closed", status="approved")
    add(db, "standard")
    query = dict(account="provider", urgency="expedited", offset=100, limit=2)
    result = ask(db, **query)
    assert "103 open expedited cases" in result[0] and "101–102 of 103" in result[0]
    assert result[2] and ids(result) == ["ref-100", "ref-101"]
    assert "SYN-HIDDEN" not in str(result)
    assert ids(ask(db, account="provider", offset=102, limit=2, urgency="expedited")) == ["ref-102"]
    empty = ask(db, offset=300)
    assert not empty[2] and not empty[1] and "105 open cases" in empty[0]
    answer, links, more = ask(db, **query, action="count")
    assert "103 open expedited cases" in answer and not links and not more
    assert ids(ask(db, status="closed")) == ["closed"]
    assert ids(ask(db, account="other-provider", status="all")) == ["other"]


def test_services_status_groups_and_sorting(db):
    add(db, "a", service_code="SYN-SVC-011", status="needs_review", external_id="CASE-SYN-011-A")
    add(db, "b", service_code="SYN-SVC-001", received=NOW - DAY, urgency="expedited")
    add(db, "c", service_code="SYN-SVC-002", received=NOW - 2 * DAY)
    add(db, "d", service_code="MRI-42", received=NOW - 3 * DAY)
    result = ask(db, service="MRI", sort="received_desc")
    assert ids(result) == ["a", "b"]
    for link in result[1]:
        assert link["label"].startswith(db.get(Case, link["id"]).case_number + " · ")
    assert "CASE-SYN-011-A" not in result[1][0]["label"]
    assert ids(ask(db, service="shoulder mri", status="needs_review")) == ["a"]
    assert ids(ask(db, service="mri-42")) == ["d"]
    assert ids(ask(db, service="SYN-SVC-002")) == ["c"]
    for key, label in (("status", "Manual review required"), ("urgency", "Expedited"),
                       ("service", "Shoulder MRI")):
        answer, links, more = ask(db, action="group", group_by=key, service="mri", limit=1)
        assert f"{label} · 1 (50.0%)" in answer and "2 open cases" in answer
        assert not links and not more


def test_dst_calendar_dates_and_receipt_groups(db):
    # New York's spring-forward Sunday is 05:00 UTC to 04:00 UTC the next day.
    for name, hours in (("saturday", -8), ("start", -7), ("end", 15), ("monday", 16)):
        stamp = NOW + timedelta(hours=hours)
        add(db, name, due=stamp, received=stamp)
    local = {"timezone": "America/New_York"}
    for deadline in ({"op": "today"}, {"op": "date", "date": "2026-03-08"}):
        assert ids(ask(db, **local, deadline=deadline)) == ["start", "end"]
    assert ids(ask(db, **local, deadline={"op": "tomorrow"})) == ["monday"]
    assert ids(ask(db, **local, received="range", start="2026-03-07", end="2026-03-08")) == [
        "saturday", "start", "end",
    ]
    assert ids(ask(db, **local, received="last_days", days=2)) == ["saturday", "start", "end"]
    answer = ask(db, **local, action="group", group_by="day", received="this_week")[0]
    assert "2026-03-08 · 2 (66.7%)" in answer and "2026-03-07 · 1 (33.3%)" in answer
    compare = ask(db, **local, action="compare", received="today")[0]
    assert "2 open cases" in compare and "2026-03-07 · 1" in compare and "+100.0%" in compare


def test_comparison_uses_previous_calendar_month_and_same_scope(db):
    for i, day in enumerate((0, 7, 8, 35, 36)):
        add(db, str(i), received=NOW - day * DAY)
    add(db, "other", received=NOW - 8 * DAY, provider="provider-other")
    answer = ask(db, "provider", action="compare", received="this_month")[0]
    assert "2 open cases" in answer and "2026-02-01 through 2026-02-28 · 2" in answer
    assert "+0.0%" in answer
    assert "undefined" in ask(db, action="compare", received="today")[0]


def test_document_filters_use_current_version_and_count_distinct_cases(db):
    for name in ("current", "old", "answered", "draft"):
        add(db, name, status="pended_info", document_version=2)
        db.flush()
        version = 1 if name == "old" else 2
        db.add(InformationRequest(case_id=name, document_version=version, requires_pdf=True,
                                  message="Synthetic", due_at=NOW, sent_at=None if name == "draft" else NOW,
                                  answered_at=NOW if name == "answered" else None))
        gap = {"criterion_id": "C1", "result": "unclear", "required_documents": ["Exam"]}
        if name == "answered":
            gap["citation"] = {"document_id": "present"}
        if name == "draft":
            gap["required_documents"] = []
        db.add(Analysis(case_id=name, document_version=version, result={"criteria": [gap, gap]}))
        if name != "draft":
            db.add(Document(case_id=name, version=1, filename="report.pdf", data=b"", sha256=name))
    assert ids(ask(db, "intake", documents="no_attachment")) == ["draft"]
    assert ids(ask(db, "provider", documents="requested_pdf")) == ["current"]
    assert ids(ask(db, "physician", documents="clinical_gap")) == ["current"]
    assert "1 open case" in ask(db, action="count", documents="clinical_gap")[0]


@pytest.mark.parametrize("account,filters", [
    ("systemadmin", {}), ("provider", {"documents": "no_attachment"}),
    ("provider", {"documents": "clinical_gap"}), ("intake", {"documents": "clinical_gap"}),
    ("nurse", {"service": "unknown procedure"}), ("nurse", {"timezone": "../invalid"}),
    ("nurse", {"action": "compare"}),
])
def test_unsupported_or_unauthorized_filters_do_not_broaden_query(db, account, filters):
    with pytest.raises(Clarify):
        ask(db, account, **filters)


def test_provider_without_scope_is_rejected(db):
    with pytest.raises(Clarify):
        execute(db, Principal("missing", "provider", ()), QueuePlan(), NOW)
