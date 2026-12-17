"""The load benchmark observes the same OCR and field extraction as the worker."""

from dataclasses import replace
from unittest.mock import Mock

import pytest


from app.libs.ocr import SourcePage
from app.services.analysis import pipeline
from app.services.policies.search import load_policies


@pytest.mark.parametrize(("label", "confidence", "saved", "kind", "expected"), [
    ("Plan ID: ALT-1", .82, None, "fax", "ALT-1"),
    ("Plan ID: ALT-1", .81, None, "fax", None),
    ("Plan ID: ALT-1\nPlan ID: OTHER", .99, None, "fax", None),
    ("Plan ID: INVALID VALUE", .99, None, "fax", None),
    ("Plan ID: ALT-1", .99, "DEMO-HEALTH", "fax", "DEMO-HEALTH"),
    ("Plan ID: ALT-1", .99, None, "attachment", "DEMO-HEALTH"),
    ("No plan provided", .99, None, "fax", "DEMO-HEALTH"),
])
def test_plan_before_service_lookup(label, confidence, saved, kind, expected):
    base = next(p for p in load_policies() if p.id == "SYN-001")
    alt = replace(base, plan_id="ALT-1", service_codes=("ALT-SVC",))
    code = "ALT-SVC" if expected == "ALT-1" else base.service_codes[0]
    page = SourcePage(1, f"{label}\nService code: {code}", confidence, "ocr")
    review = pipeline.prepare_review(
        {"plan_id": saved}, [{"id": "source", "kind": kind, "data": b"fax"}],
        Mock(return_value=[page]), (base, alt),
    )
    if expected is None:
        assert review.policy is None
        assert "plan_id" in review.result["missing_fields"]
        assert "unverified_fax_plan" in review.result["review_flags"]
    else:
        assert review.policy.plan_id == expected
        if expected == "ALT-1":
            assert review.result["extracted"]["plan_id"]["document_id"] == "source"
        else:
            assert "plan_id" not in review.result["extracted"]


def test_fax_observed_before_missing_policy_stops_review(monkeypatch):
    reader = Mock(return_value=[SourcePage(1, "Urgency: expedited", 0.95, "ocr")])
    read = Mock(wraps=pipeline._read_documents)
    extract = Mock(wraps=pipeline._extract_fields)
    monkeypatch.setattr(pipeline, "_read_documents", read)
    monkeypatch.setattr(pipeline, "_extract_fields", extract)
    model = Mock()

    result = pipeline.analyze_case(
        case={"policy_version": "unavailable"},
        documents=[{"id": "fax-1", "kind": "fax", "data": b"synthetic"}],
        reader=reader, policies=(), model=model,
    )

    read.assert_called_once()
    reader.assert_called_once_with(b"synthetic", force_ocr=True)
    extract.assert_called_once()
    assert result["extracted"]["urgency"]["document_id"] == "fax-1"
    assert result["policy_version"] == "unavailable"
    assert result["missing_fields"] == ["applicable_policy"]
    assert result["recommendation"] == "manual_review"
    assert result["model_calls"] == 0
    assert not model.mock_calls


def test_review_skips_assessment_without_clinical_evidence(monkeypatch):
    policy = next(p for p in load_policies() if p.id == "SYN-001")
    evidence = [[] for _ in policy.criteria]
    retrieve = Mock(return_value=evidence)
    assess = Mock()
    monkeypatch.setattr(pipeline, "retrieve", retrieve)
    monkeypatch.setattr(pipeline, "assess_criteria", assess)
    result = pipeline.analyze_case(
        case={"plan_id": policy.plan_id, "service_code": policy.service_codes[0]},
        documents=[{"id": "doc", "data": b"synthetic"}],
        reader=lambda *args, **kwargs: [SourcePage(1, "Clinical note.", 1, "pdf")],
        policies=(policy,), model=Mock(total_calls=2),
    )

    retrieve.assert_called_once()
    assess.assert_not_called()
    assert result["recommendation"] == "manual_review"
    assert [item["result"] for item in result["criteria"]] == ["unclear"] * len(policy.criteria)
    assert "policy_search" not in result
    assert "clinical_summary" in result
    assert result["model_calls"] == 2


def test_legacy_pipeline_imports_resolve_to_the_same_functions():
    from app.services.analysis import assessment, intake, passages, review

    assert pipeline._resolve is assessment.resolve_selections
    assert pipeline._sources is assessment.evidence_sources
    assert pipeline._policy_passages is passages.bundled_policy_passages
    assert pipeline._load_rules is passages.load_rules
    assert pipeline._passages is passages.build_passages
    assert pipeline._scrub_pages is intake.scrub_pages
    assert pipeline._initial_review is review.initial_review
    assert pipeline._finalize_review is review.finalize_review
    assert pipeline._validate is review.validate_criteria
    assert all(hasattr(pipeline, name) for name in pipeline.__all__)
