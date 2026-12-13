"""Synthetic FAX pages are visible only in the opt-in intake demo."""

from io import BytesIO

import pytest
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select

from app.models import Audit, Case


def packet(cover="Request cover"):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(300, 400))
    for label in [cover, "Second training page"]:
        pdf.drawString(20, 300, label)
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def upload(client, data):
    res = client.post("/api/intakes/fax", files={"file": ("demo.pdf", data, "application/pdf")})
    assert res.status_code == 202
    path = "/api/cases/" + res.json()["id"]
    doc_id = client.get(path).json()["documents"][0]["id"]
    return path, f"{path}/documents/{doc_id}"


def test_preview_pages_and_audit(user, sessions, monkeypatch):
    clerk = user("intake")
    path, url = upload(clerk, packet())
    monkeypatch.delenv("POLICYLENS_DEMO_FAX_PREVIEW", raising=False)
    assert "fax_preview" not in clerk.get(path).json()["documents"][0]
    assert clerk.get(url + "/fax-preview/1").status_code == 403
    monkeypatch.setenv("POLICYLENS_DEMO_FAX_PREVIEW", "1")
    assert clerk.get(path).json()["documents"][0]["fax_preview"]
    first, second = [clerk.get(url + f"/fax-preview/{n}") for n in (1, 2)]
    assert first.content != second.content
    for page in (first, second):
        assert page.status_code == 200 and page.headers["content-type"] == "image/png"
        assert page.headers["x-page-count"] == "2"
        assert "no-store" in page.headers["cache-control"]
        assert page.content.startswith(b"\x89PNG") and b"%PDF" not in page.content
    for n in (0, 3, 201):
        assert clerk.get(url + f"/fax-preview/{n}").status_code == 422
    assert clerk.get(url + "/original").status_code == 403
    assert clerk.get(url).status_code == 403
    with sessions.begin() as db:
        events = db.scalars(select(Audit).where(Audit.action == "intake_fax_preview")).all()
        assert {event.details["page"] for event in events if event.outcome == "allowed"} == {1, 2}
        assert any(event.outcome == "denied" for event in events)
        db.get(Case, path.split("/")[-1]).status = "approved"
    assert "fax_preview" not in clerk.get(path).json()["documents"][0]
    assert clerk.get(url + "/fax-preview/1").status_code == 403


@pytest.mark.parametrize("account", ["provider", "other-provider", "nurse", "physician", "systemadmin"])
def test_preview_is_intake_only(user, monkeypatch, account):
    monkeypatch.setenv("POLICYLENS_DEMO_FAX_PREVIEW", "1")
    _, url = upload(user("intake"), packet())
    assert user(account).get(url + "/fax-preview/1").status_code in {403, 404}


def test_preview_requires_matching_fax(user, monkeypatch):
    monkeypatch.setenv("POLICYLENS_DEMO_FAX_PREVIEW", "1")
    clerk = user("intake")
    path, url = upload(clerk, packet())
    other, broken = upload(clerk, b"%PDF-unreadable")
    assert clerk.get(broken + "/fax-preview/1").status_code == 422
    assert clerk.get(url.replace(path, other) + "/fax-preview/1").status_code == 404
    attachment = clerk.post(path + "/documents", files={"file": ("extra.pdf", packet("Supporting document"), "application/pdf")})
    assert attachment.status_code == 202
    assert clerk.get(path + "/documents/" + attachment.json()["id"] + "/fax-preview/1").status_code == 404
