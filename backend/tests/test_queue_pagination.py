"""Queue filters, totals and page boundaries must use the same authorized cases."""

from datetime import timedelta
from urllib.parse import quote

from app.database.models import Case, Document, InformationRequest, Job, now


def page(client, *, search="", **params):
    response = client.get("/api/cases", params={"page": 1, **params},
                          headers={"X-Queue-Search": quote(search, safe="")})
    assert response.status_code == 200, response.text
    return response.json()


def test_page_boundaries_beyond_legacy_limit(user, sessions):
    nurse = user("nurse")
    due = now() + timedelta(hours=3)
    # Case numbers determine the default order even when timestamps tie.
    rows = [Case(number=i, provider_id="provider-demo", deadline_at=due, received_at=due,
                 status="needs_review" if i == 105 else "ready") for i in range(1, 106)]
    with sessions.begin() as db:
        db.add_all(rows)
    assert len(nurse.get("/api/cases").json()["cases"]) == 100
    first = page(nurse)
    assert (first["page"], first["page_size"], len(first["cases"])) == (1, 10, 10)
    assert first["previous_id"] is None
    assert first["total"] == first["unfiltered_total"] == 105
    assert first["metrics"]["upcoming"] == 105
    assert first["metrics"]["needs_review"] == 1
    assert set(first["statuses"]) == {"ready", "needs_review"}
    second = page(nurse, page=2)
    assert first["next_id"] == second["cases"][0]["id"]
    assert second["previous_id"] == first["cases"][-1]["id"]
    pages = [page(nurse, page=p, page_size=50) for p in (1, 2, 99)]
    assert [item["id"] for batch in pages for item in batch["cases"]] == [row.id for row in rows]
    assert pages[-1]["page"] == 3 and pages[-1]["next_id"] is None
    descending = page(nurse, page_size=25, sort="case", direction="desc")
    assert [item["id"] for item in descending["cases"]] == [row.id for row in reversed(rows[-25:])]


def test_queue_defaults_to_case_number_across_deadlines_and_decisions(user, sessions):
    nurse = user("nurse")
    due = now() + timedelta(hours=1)
    with sessions.begin() as db:
        for number in reversed(range(1042, 1053)):
            db.add(Case(number=number, provider_id="provider-demo",
                        deadline_at=due + timedelta(hours=1052 - number),
                        status="approved" if number == 1045 else "ready"))
    assert [row["case_number"] for row in page(nurse)["cases"]] == [
        f"PA-{number:07d}" for number in range(1042, 1052)
    ]
    assert page(nurse, sort="deadline")["cases"][0]["case_number"] == "PA-0001052"
    assert nurse.get("/api/cases").json()["cases"][0]["case_number"] == "PA-0001052"


def test_filters_apply_before_paging_and_search_uses_visible_values(user, sessions):
    nurse = user("nurse")
    due = now() - timedelta(hours=1)
    with sessions.begin() as db:
        db.add_all(Case(number=i, provider_id="provider-demo", deadline_at=due,
                        status="received") for i in range(1, 12))
        match = Case(number=12, provider_id="provider-demo", deadline_at=due, status="needs_review",
                     assigned_to="nurse", urgency="expedited", service_code="SYN-SVC-001",
                     external_id="CASE-SYN-012-A")
        db.add(match)
        db.add(Case(number=13, provider_id="provider-demo", deadline_at=due, status="partially_approved",
                    member_id="SYN-MEMBER-028", external_id="SYN-MEMBER-028"))
    for search in ("pa-0000012", "lumbar mri", "CASE-SYN-012-A", match.id):
        result = page(nurse, search=search)
        assert result["total"] == 1 and result["unfiltered_total"] == 13
        assert result["cases"][0]["id"] == match.id
    for search in ("SYN-MEMBER-028", "%", "_"):
        assert page(nurse, search=search)["total"] == 0
    assert page(nurse, status="partial")["total"] == 1
    assert page(nurse, metric="overdue")["total"] == 12
    assert page(nurse, actionable=True)["total"] == 1
    filtered = page(nurse, metric="expedited", status="needs_review", urgency="expedited",
                    assignment="mine", actionable=True)
    assert filtered["total"] == filtered["unfiltered_total"] == 1
    assert filtered["metrics"]["open"] == filtered["metrics"]["expedited"] == 1
    assert page(nurse, assignment="unassigned", metric="expedited")["total"] == 0


def test_display_sort_and_unverified_fax_urgency_across_pages(user, sessions):
    nurse = user("nurse")
    due = now() + timedelta(hours=2)
    with sessions.begin() as db:
        db.add_all(Case(number=i, provider_id="provider-demo", deadline_at=due,
                        service_code="SYN-SVC-001") for i in range(1, 11))
        fax = Case(number=11, provider_id="provider-demo", deadline_at=due + timedelta(hours=1),
                   service_code="SYN-SVC-002")
        db.add(fax)
        db.flush()
        db.add(Document(case_id=fax.id, kind="fax", version=1, filename="sample.pdf",
                        data=b"synthetic", sha256="a" * 64))
    # Cataract Extraction precedes Lumbar MRI despite its later deadline and larger code.
    assert page(nurse, sort="service")["cases"][0]["id"] == fax.id
    assert page(nurse, sort="service", direction="desc", page=2)["cases"][0]["id"] == fax.id
    assert page(nurse, urgency="standard")["total"] == 10
    unverified = page(nurse, urgency="unverified")
    assert unverified["total"] == 1 and unverified["cases"][0]["urgency_review"] == "pending"
    assert page(user("provider"), urgency="unverified")["total"] == 0


def test_review_panel_for_failed_analysis_visible_gaps_and_clinical_review(user, sessions):
    with sessions.begin() as db:
        rows = [Case(number=i, deadline_at=now(), status="needs_review", provider_id="provider-demo",
                     missing_fields=["attachments"] if i == 2 else []) for i in range(1, 4)]
        db.add_all(rows)
        db.flush()
        db.add(Job(case_id=rows[0].id, document_version=1, status="failed"))
    assert [row["review_panel"] for row in page(user("physician"))["cases"]] == [
        "overview", "overview", "evidence",
    ]
    assert all("review_panel" not in row for row in page(user("provider"))["cases"])


def test_inboxes_and_counts_respect_role_and_provider_scope(user, sessions):
    due = now() + timedelta(hours=1)
    with sessions.begin() as db:
        for i in range(1, 25):
            sent = i > 12
            row = Case(number=i, provider_id="provider-other" if i == 24 else "provider-demo",
                       status="pended_info" if sent else "needs_review", deadline_at=due)
            db.add(row)
            db.flush()
            db.add(InformationRequest(case_id=row.id, document_version=1, message="Synthetic request",
                                      clinical=i == 12, requires_pdf=False, sent_at=now() if sent else None,
                                      due_at=due - timedelta(minutes=i)))
    drafts = page(user("nurse"), inbox=True, page=2)
    assert drafts["total"] == 12
    assert all(row["review_panel"] == "overview" for row in drafts["cases"])
    assert [item["case_number"] for item in drafts["cases"]] == ["PA-0000002", "PA-0000001"]
    assert page(user("intake"), inbox=True)["total"] == 11
    provider = user("provider")
    inbox = page(provider, inbox=True, page=2)
    assert inbox["total"] == inbox["unfiltered_total"] == inbox["metrics"]["open"] == 11
    assert [item["case_number"] for item in inbox["cases"]] == ["PA-0000013"]
    assert "assigned_to" not in inbox["cases"][0]
    assert page(provider, search="PA-0000024")["total"] == 0
    assert provider.get("/api/cases?page=1&assignment=mine").status_code == 403
    assert provider.get("/api/cases?page=1&sort=assignment").status_code == 403
    assert user("systemadmin").get("/api/cases?page=1").status_code == 403


def test_invalid_parameters_and_empty_queue(user):
    nurse = user("nurse")
    for invalid in ("page=0", "page_size=11", "sort=unknown", "direction=unknown", "metric=unknown"):
        assert nurse.get("/api/cases?" + invalid).status_code == 422
    empty = page(nurse, page=2)
    assert empty["page"] == 1 and empty["total"] == 0 and empty["cases"] == []
    assert empty["previous_id"] is None and empty["next_id"] is None
