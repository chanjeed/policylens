"""Exercise the validation boundary independently of stochastic generation."""

import json

import pytest

from app.services.analysis.assessment import Finding, Findings
from app.services.analysis.review import finalize_review
from app.services.policies.search import Passage, load_policies
from evals.run_quality import DATASET

LABELS = {r["case_id"]: r for r in json.loads((DATASET / "evaluation/labelled_cases.json").read_text())}
POLICIES = {p.id: p for p in load_policies()}


def review(case_id, clinical_status):
    row = LABELS["CASE-SYN-" + case_id]
    policy = POLICIES[row["policy_id"]]
    findings, evidence = [], []
    for index, expected in enumerate(row["expected_criteria"]):
        citation = expected["citation"]
        key = f"P{index + 1}"
        quote = citation["excerpt"]
        if index == 1:
            quote = "Recorded observation " + quote
        evidence.append([Passage(key, row["attachment"], citation["page"], quote)])
        findings.append(Finding(criterion_id=expected["criterion_id"], passage=key,
                                excerpt=quote, result=clinical_status if index == 1 else "met"))
    result = {"review_flags": [], "missing_fields": [], "recommendation": "manual_review"}
    return finalize_review(result, policy, Findings(findings=findings), evidence)


@pytest.mark.parametrize("case_id", "002-K 005-K 006-A 007-K 008-A 010-A 010-K 014-A 016-A 016-K 020-K".split())
def test_supported_observation_still_needs_explicit_model_finding(case_id):
    assert review(case_id, "unclear")["recommendation"] == "manual_review"
    assert review(case_id, "met")["recommendation"] == "approve"


@pytest.mark.parametrize("case_id", "006-K 011-A 019-A 007-B 002-H 002-L 002-J".split())
def test_unqualified_conflicting_or_excluded_evidence_cannot_pass(case_id):
    assert review(case_id, "met")["recommendation"] == "manual_review"


def test_task_difficulty_without_the_required_cause_needs_review():
    # Difficulty reading a dial alone does not establish reduced vision as the cause.
    result = review("020-A", "met")
    assert result["recommendation"] == "manual_review"
    assert "clinical_corroboration_required" in result["review_flags"]
