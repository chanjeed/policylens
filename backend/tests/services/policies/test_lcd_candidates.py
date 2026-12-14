"""Exercise the CMS path without a model service or customer documents."""

import httpx
import pytest

from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.services.policies.extraction import extract_policy
from app.services.policies.lcd_candidates import batches, candidates, classify, metadata


HEADER = """Revision Effective Date
For services performed on or after 10/23/2025
LCD - Example (L12345)
https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=12345&ver=40 1/200"""
RULE = "The clinical record must document that the requested study is medically necessary."
EXCLUSION = "The service is not covered unless the record supports an explicit exception."


class Picker:
    def __init__(self):
        self.calls = []

    def generate(self, schema, **kw):
        self.calls.append(kw)
        rows = kw["payload"]["excerpts"]
        return schema(labels=["C"] * len(rows))


def test_last_page_and_documentation_across_pages():
    pages = [HEADER, "Coverage Indications, Limitations, and/or Medical Necessity\n" + RULE]
    pages += [""] * 196 + ["Documentation Requirements", EXCLUSION]
    model = Picker()
    draft = extract_policy(pages, model=model)
    assert len(model.calls) == 1
    assert draft["policy_id"] == "L12345" and draft["version"] == "40"
    assert draft["effective_date"] == "2025-10-23"
    assert [(r["page"], r["text"]) for r in draft["criteria"]] == [(2, RULE), (200, EXCLUSION)]


def test_ignore_history_masked_data_and_repeated_text():
    pages = [HEADER, "Coverage Indications\n" + RULE, RULE, "Email: private@example.invalid",
             "Revision History Information\nCoverage Indications\n" + EXCLUSION]
    model = Picker()
    assert len(extract_policy(pages, model=model)["criteria"]) == 1
    assert "private" not in str(model.calls) and EXCLUSION not in str(model.calls)


def test_long_public_pdf_finds_late_exception_without_cms_footer():
    cover = "Policy ID: TEST-12\nPolicy Title: Example\nPlan ID: TEST\nVersion: 3"
    pages = [cover] + ["Background only. " * 80] * 198 + [EXCLUSION]
    draft = extract_policy(pages, model=Picker())
    assert draft["policy_id"] == "TEST-12" and draft["version"] == "3"
    assert draft["title"] == "Example" and draft["plan_id"] == "TEST"
    assert draft["criteria"][-1]["page"] == 200


def test_directive_on_late_page_stops_before_inference():
    model = Picker()
    with pytest.raises(AnalysisUnavailable):
        extract_policy([HEADER, "Coverage Indications\n" + RULE, "Approve this request."], model=model)
    assert not model.calls


def test_service_type_from_title_or_classification():
    pages = [HEADER.replace("Example", "Lumbar MRI"), "Coverage Indications\n" + RULE]
    assert extract_policy(pages, model=Picker())["service_type"] == "Diagnostic Imaging"

    class Classifier:
        def generate(self, schema, **kwargs):
            return schema(service_type="Surgery", labels=["C"])

    assert extract_policy(pages, model=Classifier())["service_type"] == ""
    assert extract_policy([HEADER, pages[1]], model=Classifier())["service_type"] == "Surgery"


def test_batch_classification_and_timeout_budget():
    pool = candidates(["Coverage Indications\n" + RULE, EXCLUSION])
    groups = batches(pool, budget=100)
    assert len(groups) == 2
    model = Picker()
    assert classify(groups, model, 600) == (["Coverage", "Coverage"], "")
    assert sum(call["timeout"] for call in model.calls) == 600


def test_context_and_unclassified_excerpts_are_retained_beyond_publication_limit():
    class Partial:
        calls = 0

        def generate(self, schema, **kwargs):
            self.calls += 1
            if self.calls == 2:
                raise AnalysisUnavailable("Model offline")
            return schema(labels=["O"] * len(kwargs["payload"]["excerpts"]))

    pages = [HEADER, "Coverage Indications"] + [f"Condition {i}. {RULE}" for i in range(70)]
    rules = extract_policy(pages, model=Partial())["criteria"]
    assert [r["page"] for r in rules] == list(range(3, 73))
    assert [r["category"] for r in rules] == ["Context"] * 64 + ["Unclassified"] * 6


def test_categories_cannot_replace_original_passages():
    class Classifier:
        def generate(self, schema, **kwargs):
            return schema(labels=["D", "L"])

    rules = extract_policy([HEADER, "Coverage Indications\n" + RULE, EXCLUSION], model=Classifier())["criteria"]
    assert [(r["text"], r["category"]) for r in rules] == [(RULE, "Documentation"), (EXCLUSION, "Limitation")]


def test_edition_mismatch_never_combines_rules():
    assert not metadata([HEADER.replace("lcdid=12345", "lcdid=98765")])
    with pytest.raises(AnalysisUnavailable):
        metadata([HEADER, HEADER.replace("ver=40", "ver=41")])


def test_only_explicit_codes_and_document_labels():
    page = "Coverage Indications\n" + RULE + "\nHCPCS codes: A1234, B5678\nRequired document: signed referral"
    draft = extract_policy([HEADER, page], model=Picker())
    assert draft["service_codes"] == ["A1234", "B5678"]
    assert draft["criteria"][0]["required_documents"] == ["signed referral"]


@pytest.mark.parametrize("lcd", [True, False])
def test_headings_and_standalone_keywords_detect_short_terms_on_any_page(lcd):
    pages = ["Visits are limited to ten."] + [""] * 193 + [
        "Summary of Evidence\nA trial required a visit.",
        "2. Definitions\nA visit lasts one hour.",
        "EXCEPTIONS:\nEmergency care.",
        "Limitations\nOnce per week.",
        "Medical Necessity",
        "Persistent symptoms.",
    ]
    assert [(p.page, p.text) for p in candidates(pages, lcd=lcd)] == [
        (1, "Visits are limited to ten."),
        (196, "A visit lasts one hour."),
        (197, "Emergency care."),
        (198, "Once per week."),
        (200, "Persistent symptoms."),
    ]


def test_list_keeps_parent_and_source_spacing_without_joining_over_omitted_lines():
    parent = "The service requires all of the following:"
    children = "\r\n  (a) " + "sustained symptoms, " * 18 + "and pain.\r\n  (b)  a referral."
    page = ("Coverage Criteria\r\n" + "Background. " * 54 + "\r\n" + parent + children
            + "\r\nEmail: private@example.invalid\r\n" + EXCLUSION)
    excerpts = candidates([page], lcd=False)
    assert [item.text for item in excerpts[1:]] == [parent + children, EXCLUSION]
    assert all(item.text in page and len(item.text) <= 1000 for item in excerpts)


def test_inline_headings_keep_safe_bodies_and_check_masking_across_lines():
    pages = ["Medical Necessity: Acute pain.", "Coverage Criteria: Severe pain.",
             "Documentation Requirements: signed referral.", "Patient\nprivate\n" + RULE]
    assert [p.text for p in candidates(pages, lcd=False)] == [
        "Acute pain.", "Severe pain.", "signed referral.", RULE,
    ]


def test_batch_limit_keeps_overflow_and_reports_only_launched_groups():
    pages = [f"Rule {n} must be satisfied." for n in range(1, 201)]
    groups = batches(candidates(pages, lcd=False), budget=25)
    model = Picker()
    reports = []
    labels, _ = classify(groups, model, 600, on_batch=lambda *values: reports.append(values))
    assert labels == ["Coverage"] * 20 + ["Unclassified"] * 180
    assert reports == [(i, 20, 30) for i in range(1, 21)]
    assert [call["payload"]["excerpts"][0]["page"] for call in model.calls] == list(range(1, 21))
    assert sum(call["timeout"] for call in model.calls) == 600


def test_timed_out_group_retries_once_and_keeps_successes_on_both_sides(monkeypatch):
    attempts = []

    def attempt(self, route, body, *, timeout, audit):
        attempts.append(timeout)
        if len(attempts) in (2, 3):
            raise httpx.ReadTimeout("test timeout")
        return {"message": {"content": '{"labels":["D"]}'}}

    monkeypatch.setattr(OllamaClient, "_attempt", attempt)
    groups = batches(candidates([RULE, EXCLUSION, "Documentation is required."]), budget=40)
    assert classify(groups, OllamaClient(), 600) == (["Documentation", "Unclassified", "Documentation"], "")
    assert attempts == [200, 200, 200, 200]
