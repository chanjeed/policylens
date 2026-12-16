from app.libs.ocr import SourcePage
from app.services.analysis.intake import extract_fields


def test_fax_misread_separator_preserves_confidence():
    identifier = "12345678-abcd-4321-8123-123456789abc"
    text = f"Provider ID; {identifier}\nMember ID; SYN-MEMBER-009\nService date; 2026-01-09"
    fields = {}
    extract_fields([("fax", SourcePage(1, text, 0.73, "ocr"))], fields, policies=())
    assert fields["provider_id"] == {"value": identifier, "confidence": 0.73, "source": "ocr page 1"}
    assert fields["member_id"]["value"] == "SYN-MEMBER-009"
    assert fields["service_date"]["value"] == "2026-01-09"


def test_fax_does_not_guess_damaged_values():
    text = "Provider ID; 1Q345678-abcd-4321-8123-123456789abc\nDiagnosis codes: 054.50\nService date; 2026-02-30"
    fields = {}
    extract_fields([("fax", SourcePage(1, text, 0.73, "ocr"))], fields, policies=())
    assert not fields
