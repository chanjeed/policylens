from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.libs import ocr
from app.libs.ocr import _ocr_line, _render_dpi
from app.services.analysis.intake import extract_fields
from app.services.analysis.review import initial_review


def test_retry_is_only_a_review_candidate(monkeypatch):
    image = Image.new("L", (300, 100), "white")
    bounds = [(0, 20), (30, 60)]
    monkeypatch.setattr(ocr, "_run", lambda *a, **kw: b"2024-02-29\n")
    candidate = ocr._retry_date(image, ["Encounter date", "2O24-O2-29"], bounds)
    assert candidate == "2024-02-29"
    page = ocr.SourcePage(1, "Encounter date\n2O24-O2-29", 0.99, "ocr", candidate)
    fields = {}
    extract_fields([("fax", page)], fields, policies=())
    review = initial_review({"missing_fields": ["service_date"]}, fields, [], [], None)
    assert "low_confidence_service_date" in review["review_flags"]
    assert "service_date" in review["missing_fields"]
    fields = {}
    clean = ocr.SourcePage(2, "Service date: 2024-03-01", 0.98, "ocr")
    extract_fields([("fax", page), ("fax", clean)], fields, policies=())
    assert fields["service_date"]["value"] == "2024-03-01"
    monkeypatch.setattr(ocr, "_run", lambda *a, **kw: b"2023-02-29")
    assert ocr._retry_date(image, ["Encounter date", "2O23-O2-29"], bounds) is None


def test_split_uuid_must_be_complete_and_alone():
    words = ["abcd", "1234-abcd-4321-8123-123456789abc"]
    assert _ocr_line(words) == "".join(words)
    assert _ocr_line(["note", *words]) == "note " + " ".join(words)
    assert _ocr_line(["Q", words[1]]) == "Q " + words[1]


@pytest.mark.parametrize(("dpi", "expected"), [(45, 150), (100, 150), (101, 180), (180, 180), (200, 220)])
def test_scan_resolution(dpi, expected):
    pdf = BytesIO()
    Image.new("L", (375, 500), "white").save(pdf, format="PDF", resolution=dpi)
    assert _render_dpi(PdfReader(pdf).pages[0]) == expected


def test_no_image_keeps_original_resolution():
    assert _render_dpi(PdfWriter().add_blank_page(width=612, height=792)) == 220
