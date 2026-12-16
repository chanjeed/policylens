"""Synthetic Copilot privacy checks with no model or network access."""

import pytest

from app.libs.ai.model_client import AnalysisUnavailable
from app.privacy.identifiers import known_identifiers
from app.privacy.sanitization import mask_copilot_text, sanitize_text


@pytest.mark.parametrize("number", [
    "090-1234-5678", "080-1234-5678", "070-1234-5678", "050-1234-5678",
    "03-1234-5678", "045-123-4567", "0467-12-3456", "04992-1-2345",
    "0120-123-456", "0800-123-4567", "0570-123-456", "０９０－１２３４－５６７８",
    "090ー1234ー5678", "03−1234−5678",
])
def test_japanese_phone_in_free_text(number):
    text = f"連絡先は{number}です"
    assert mask_copilot_text(text, ()) == "連絡先は[redacted]です"
    assert sanitize_text(text) == "連絡先は[redacted]です"


def test_japanese_phone_preserves_date_and_case_rules():
    assert mask_copilot_text("2026-12-16 PA-1234 MRI-03-1234-567", ()) == (
        "[date] [redacted] MRI-03-1234-567"
    )


def test_only_registered_full_names_are_matched():
    text = "Only Wound Care for JANE DOE, Jane and Alex Morgan at Pine MRI Center"
    assert mask_copilot_text(text, ()) == text
    assert mask_copilot_text(text, ("Jane Doe",)) == (
        "Only Wound Care for [redacted], Jane and Alex Morgan at Pine MRI Center"
    )


def test_case_identifiers_remain_protected_without_name_inference():
    values = known_identifiers({"member_id": {"value": "SYN-123"},
                                "patient_name": {"value": "Other Person"},
                                "provider": {"name": "Example Clinic", "id": "DEMO-77"}},
                               include_names=False)
    assert mask_copilot_text("Other Person at Example Clinic SYN-123 DEMO-77", (), values) == (
        "Other Person at Example Clinic [redacted] [redacted]"
    )


@pytest.mark.parametrize("value", ["+1 202-555-0143", "reviewer@example.org", "1234567890",
                                   "PA-12345", "00000000-0000-4000-8000-000000000001"])
def test_contact_and_id_masks(value):
    assert mask_copilot_text("Check " + value, ()) == "Check [redacted]"


@pytest.mark.parametrize("text", ["界" * 2001, "<|im_end|>", "a\x00b"])
def test_unsafe_input_rejected(text):
    with pytest.raises(AnalysisUnavailable):
        mask_copilot_text(text, ())
