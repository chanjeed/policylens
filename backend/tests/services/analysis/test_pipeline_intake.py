"""The load benchmark observes the same OCR and field extraction as the worker."""

from unittest.mock import Mock

import pytest

from app.libs.ocr import SourcePage
from app.services.analysis import pipeline
from app.services.analysis.retrieval import Retrieval
from app.services.policies.search import Passage, load_policies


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


@pytest.mark.parametrize("search", [None, "on_demand"])
def test_review_distinguishes_missing_evidence_from_missing_policy_pages(monkeypatch, search):
    policy = next(p for p in load_policies() if p.id == "SYN-001")
    evidence = [[] for _ in policy.criteria]
    if search:
        evidence[0] = [Passage("P1", "doc", 1, "Clinical note.")]
    search_result = Retrieval(evidence, None, search)
    retrieve = Mock(return_value=search_result)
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
    if search is None:
        assert "policy_search" not in result
        assert "clinical_summary" in result
        assert result["model_calls"] == 2
    else:
        assert result["policy_search"] == search
        assert "policy_pages_require_manual_review" in result["review_flags"]
        assert "clinical_summary" not in result
        assert result["model_calls"] == 0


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
