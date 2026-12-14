"""Only verified intake values may leave the FAX rendering boundary."""

from io import BytesIO

import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import select

from app.services.documents.fax_fields import render_fax_field
from app.database.models import Analysis, Audit, Case
from app.libs.ocr import UnreadableDocument
from app.workers.processor import process_once


def packet(cover="Urgency: standard"):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=(300, 400))
    for label in [cover, "Clinical notes: private findings"]:
        pdf.drawString(20, 300, label)
        if label == cover:
            pdf.drawString(20, 245, "Diagnosis codes: M54.50")
            pdf.drawString(20, 190, "Service code: SYN-SVC-001")
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def test_service_code_only_and_no_ambiguous_crops():
    pdf = packet()
    png = render_fax_field(pdf, 1, "service_code", "SYN-SVC-001")
    assert Image.open(BytesIO(png)).width < 500
    for data, field, value in (
        (pdf, "urgency", "expedited"),
        (packet("Urgency: standard confidential"), "urgency", "standard"),
        (packet("Diagnosis codes: M54.50"), "diagnosis_codes", "M54.50"),
        (pdf, "member_id", "standard"),
    ):
        with pytest.raises(UnreadableDocument):
            render_fax_field(data, 1, field, value)


def upload(client, data):
    res = client.post("/api/intakes/fax", files={"file": ("demo.pdf", data, "application/pdf")})
    assert res.status_code == 202
    path = "/api/cases/" + res.json()["id"]
    doc_id = client.get(path).json()["documents"][0]["id"]
    return path, f"{path}/documents/{doc_id}"


def test_only_current_ocr_field_is_visible(user, sessions, monkeypatch):
    clerk = user("intake")
    path, url = upload(clerk, packet())
    field = url + "/fax-fields/urgency"
    monkeypatch.delenv("POLICYLENS_DEMO_FAX_PREVIEW", raising=False)
    assert "fax_preview" not in clerk.get(path).json()["documents"][0]
    assert clerk.get(field).status_code == 403
    monkeypatch.setenv("POLICYLENS_DEMO_FAX_PREVIEW", "1")
    assert clerk.get(field).status_code == 422
    assert process_once(sessions)
    assert clerk.get(path).json()["documents"][0]["fax_preview"]
    for name in ("urgency", "diagnosis_codes"):
        response = clerk.get(url + "/fax-fields/" + name)
        assert response.status_code == 200, response.text if response.status_code != 200 else ""
        assert response.headers["content-type"] == "image/png"
        assert "no-store" in response.headers["cache-control"]
        assert "x-page-count" not in response.headers
        image = Image.open(BytesIO(response.content))
        assert 10 < image.width < 500 and 5 < image.height < 100
        assert image.convert("L").getextrema()[0] < 100
    for suffix in ("", "/original", "/fax-preview/1", "/fax-preview/2", "/fax-fields/member_id",
                   "/fax-fields/provider_npi", "/fax-fields/clinical_findings", "/fax-fields/1"):
        assert clerk.get(url + suffix).status_code in (403, 404)
    with sessions.begin() as db:
        events = db.scalars(select(Audit).where(Audit.action == "intake_fax_field")).all()
        assert {e.details["field"] for e in events if e.outcome == "allowed"} == {"urgency", "diagnosis_codes"}
        assert any(e.outcome == "denied" for e in events)
        analysis = db.scalar(select(Analysis))
        original = analysis.result["extracted"]["urgency"]
        assert original["document_id"] == url.split("/")[-1]
        analysis.result = {"extracted": {"urgency": dict(original, document_id="other")}}
    assert clerk.get(field).status_code == 422
    with sessions.begin() as db:
        db.get(Case, path.split("/")[-1]).document_version += 1
    assert clerk.get(field).status_code == 422
    with sessions.begin() as db:
        db.get(Case, path.split("/")[-1]).status = "approved"
    assert "fax_preview" not in clerk.get(path).json()["documents"][0]
    assert clerk.get(field).status_code == 403


@pytest.mark.parametrize("account", ["provider", "other-provider", "nurse", "physician", "systemadmin"])
def test_preview_is_intake_only(user, monkeypatch, account):
    monkeypatch.setenv("POLICYLENS_DEMO_FAX_PREVIEW", "1")
    _, url = upload(user("intake"), packet())
    assert user(account).get(url + "/fax-fields/urgency").status_code in {403, 404}


def test_preview_requires_matching_fax(user, monkeypatch):
    monkeypatch.setenv("POLICYLENS_DEMO_FAX_PREVIEW", "1")
    clerk = user("intake")
    path, url = upload(clerk, packet())
    other, broken = upload(clerk, b"%PDF-unreadable")
    assert clerk.get(broken + "/fax-fields/urgency").status_code == 422
    assert clerk.get(url.replace(path, other) + "/fax-fields/urgency").status_code == 404
    attachment = clerk.post(path + "/documents", files={"file": ("extra.pdf", packet("Supporting document"), "application/pdf")})
    assert attachment.status_code == 202
    assert clerk.get(path + "/documents/" + attachment.json()["id"] + "/fax-fields/urgency").status_code == 404
