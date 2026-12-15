"""Keep citation selection, trace order and recommendation behavior aligned."""

from dataclasses import replace

from app.services.analysis.assessment import Finding, Findings
from app.services.analysis.review import finalize_review
from app.services.policies.search import Criterion, Passage, load_policies


def review_alternatives(*results):
    criterion = Criterion("C", "Either observation", (), 1, (1,), ("pain", "swelling"))
    policy = replace(load_policies()[0], criteria=(criterion,))
    passages = [
        Passage("P1", "report", 1, "Pain is not documented."),
        Passage("P2", "report", 2, "Swelling is documented."),
    ]
    findings = [
        Finding(criterion_id=f"C-{i}", result=status, passage=passages[i - 1].key,
                excerpt=passages[i - 1].text.lower())
        for i, status in results
    ]
    trace = []
    initial = dict(missing_fields=[], review_flags=[], recommendation="manual_review")
    result = finalize_review(initial, policy, Findings(findings=findings), [passages], trace)
    return result, trace


def test_unchanged_positive_beats_ambiguous_positive_and_keeps_original_quote():
    result, trace = review_alternatives((2, "met"), (1, "met"))
    assert [row["reason"] for row in trace] == ["ambiguous_negation", "unchanged"]
    assert result["criteria"][0]["citation"] == {
        "document_id": "report", "page": 2, "excerpt": "Swelling is documented.",
    }
    assert result["recommendation"] == "approve"


def test_positive_with_ambiguous_negation_requires_corroboration():
    result, trace = review_alternatives((1, "met"), (2, "not_met"))
    assert result["criteria"][0]["result"] == "met"
    assert trace[0]["reason"] == "ambiguous_negation"
    assert result["review_flags"] == ["clinical_corroboration_required"]
    assert result["recommendation"] == "manual_review"


def test_duplicate_and_missing_findings_remain_distinct_in_trace():
    result, trace = review_alternatives((2, "met"), (2, "not_met"))
    assert [row["reason"] for row in trace] == ["missing_finding", "duplicate_finding"]
    assert result["criteria"][0]["result"] == "unclear"
    assert result["criteria"][0]["citation"] is None
    assert result["recommendation"] == "manual_review"
