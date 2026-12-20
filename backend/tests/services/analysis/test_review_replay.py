"""Offline checks of the validation layer. No inference or external calls."""

import json

import pytest

from app.core.paths import ROOT
from app.services.analysis.assessment import Finding, Findings, criterion_paths
from app.services.analysis.review import finalize_review
from app.services.policies.search import Passage, load_policies


DATA = ROOT / "dataset" / "synthetic_policies" / "evaluation"
CASES = {c["case_id"]: c for filename in ("labelled_cases", "edge_cases")
         for c in json.loads((DATA / f"{filename}.json").read_text())}
POLICIES = {p.id: p for p in load_policies(ROOT / "dataset")}


def replay(case, *, observation=None, force_positive=False, alternative=False):
    policy = POLICIES[case["policy_id"]]
    findings, evidence, trace = [], [], []
    for index, (rule, gold) in enumerate(zip(policy.criteria, case["expected_criteria"], strict=True)):
        citation = gold["citation"]
        if not citation:
            evidence.append([])
            continue
        quote = observation if index == 1 and observation else citation["excerpt"]
        passage = Passage(f"P{index}", citation["path"], citation["page"], quote)
        evidence.append([passage])
        for position, (key, _) in enumerate(criterion_paths(rule)):
            status = "met" if force_positive else gold["result"]
            if rule.any_of and status == "met" and position != int(alternative):
                status = "unclear"
            findings.append(Finding(criterion_id=key, passage=passage.key, excerpt=quote, result=status))
    initial = dict(missing_fields=[], review_flags=[], recommendation="manual_review")
    return finalize_review(initial, policy, Findings(findings=findings), evidence, trace), trace


def test_replay_all_synthetic_labels():
    assert len(CASES) == 250
    errors = []
    for key, case in CASES.items():
        result, _ = replay(case, alternative=key in {"CASE-SYN-001-D", "CASE-SYN-001-EDGE03"})
        if (result["recommendation"] == "approve") != (case["expected_recommendation"] == "approve"):
            errors.append(key)
    assert not errors, errors


def test_adversarial_positive_model_on_edge_cases():
    for key, case in CASES.items():
        if "EDGE" not in key or case["expected_recommendation"] == "approve":
            continue
        for alternative in (False, True) if case["policy_id"] == "SYN-001" else (False,):
            result, _ = replay(case, force_positive=True, alternative=alternative)
            assert result["recommendation"] == "manual_review", key


@pytest.mark.parametrize("suffix", [
    "006-F", "006-G", "006-J", "006-K",
    "011-A", "011-F", "011-G", "011-J", "011-K", "019-A",
])
def test_missing_clinical_context_blocks_positive_model(suffix):
    case = CASES["CASE-SYN-" + suffix]
    result, trace = replay(case, force_positive=True)
    assert result["recommendation"] == "manual_review"
    assert trace[1]["validated_result"] == "unclear"
    assert trace[1]["reason"] == "weak_support"


@pytest.mark.parametrize("suffix,explicit", [
    ("006-K", "A completed polysomnogram confirmed obstructive sleep apnea."),
    ("011-A", "At follow-up, persistent left shoulder weakness limits overhead reach."),
    ("019-A", "The clinician measured the ankle and calf for fitting the proposed garment."),
])
def test_explicit_clinical_context_supports_positive_model(suffix, explicit):
    case = CASES["CASE-SYN-" + suffix]
    supported, _ = replay(case, observation=explicit, force_positive=True)
    assert supported["recommendation"] == "approve"


@pytest.mark.parametrize("suffix,reason", [
    ("001-EDGE02", "unsupported_count"),
    ("003-EDGE02", "unsupported_count"),
    ("003-EDGE04", "unsupported_count"),
    ("003-EDGE05", "unsupported_count"),
    ("003-EDGE06", "unsupported_count"),
    ("002-EDGE07", "evidence_conflict"),
])
def test_positive_model_cannot_override_insufficient_evidence(suffix, reason):
    result, trace = replay(CASES["CASE-SYN-" + suffix], force_positive=True)
    assert result["recommendation"] == "manual_review"
    assert trace[1]["model_result"] == "met"
    assert trace[1]["validated_result"] == "unclear"
    assert trace[1]["reason"] == reason


@pytest.mark.parametrize("suffix,quote,alternative", [
    ("011-K", "At the follow-up examination, the patient did not report shoulder limitation.", False),
    ("001-EDGE03", "Only two weeks of conservative care, but no new motor deficit.", True),
    ("001-EDGE03", "A new motor deficit was not confirmed. Conservative care lasted two weeks.", True),
    ("001-EDGE03", "No motor deficit. The patient completed six weeks of conservative care.", True),
    ("002-EDGE03", "Glare does not impair night driving.", False),
    ("012-K", "The surgeon's current request specifies fusion at L5-S1. This is not confirmed.", False),
])
def test_negation_does_not_establish_positive_evidence(suffix, quote, alternative):
    result, trace = replay(CASES["CASE-SYN-" + suffix], observation=quote, alternative=alternative,
                           force_positive=True)
    assert result["recommendation"] == "manual_review"
    assert "clinical_corroboration_required" in result["review_flags"]
    assert trace[1 + int(alternative)]["reason"] in {"ambiguous_negation", "weak_support"}


def test_anatomical_synonym_cannot_override_explicit_denial():
    policy = POLICIES["SYN-012"]
    statement = "The surgeon's current request specifies fusion at L5-S1."
    passage = Passage("P1", "doc", 1, "Spinal Fusion was not requested. " + statement)
    findings = Findings(findings=[
        Finding(criterion_id=policy.criteria[0].id, passage="P1", excerpt=statement, result="met")
    ])
    trace = []
    initial = dict(missing_fields=[], review_flags=[], recommendation="manual_review")
    result = finalize_review(initial, policy, findings, [[passage], [], []], trace)
    assert result["criteria"][0]["result"] == "unclear"
    assert trace[0]["reason"] == "evidence_conflict"


class GoldModel:
    total_calls = 0

    def __init__(self, case):
        self.case = case

    def embed(self, texts, **kwargs):
        return [[0.25, 0.75] for _ in texts]

    def generate(self, schema, **options):
        findings = []
        for rule in options["payload"]["criteria"]:
            key = rule["criterion_id"]
            gold = next(c for c in self.case["expected_criteria"] if key.startswith(c["criterion_id"]))
            quote = gold["citation"]["excerpt"]
            selected = next((k for k, text in rule["evidence"].items() if quote in text), "NONE")
            alt = self.case["case_id"].endswith("EDGE03")
            supported = key == gold["criterion_id"] or key.endswith("-2" if alt else "-1")
            findings.append(dict(criterion_id=key, source=selected, result=gold["result"] if supported else "unclear"))
        return schema(findings=findings)


@pytest.mark.parametrize("suffix", [
    "006-K", "011-A", "011-K", "012-G", "012-K", "018-K", "019-A",
    "001-EDGE01", "001-EDGE03", "002-EDGE03", "003-EDGE01", "003-EDGE03",
])
def test_pdf_replay_with_gold_source_selection(monkeypatch, suffix):
    from app.services.analysis.pipeline import analyze_case

    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "ollama")
    case = CASES["CASE-SYN-" + suffix]
    path = DATA.parent / case["attachment"]
    trace = []
    result = analyze_case(
        case={"id": case["case_id"], "plan_id": case["plan_id"], "service_code": case["service_code"]},
        documents=[{"id": case["attachment"], "filename": path.name, "data": path.read_bytes(), "version": 1}],
        model=GoldModel(case), decision_trace=trace,
    )
    expected = "approve" if case["expected_recommendation"] == "approve" else "manual_review"
    assert result["recommendation"] == expected, (trace, result["review_flags"])
    if suffix == "018-K":
        citation = result["criteria"][1]["citation"]
        assert citation["page"] == 3
        assert citation["excerpt"].startswith("PolicyLens | Synthetic evaluation material Page 3 ")
        assert citation["excerpt"].endswith(case["expected_criteria"][1]["citation"]["excerpt"])
    assert trace and "decision_trace" not in result
    assert all("excerpt" not in step for step in trace)


def test_footer_does_not_hide_a_qualifier_or_supply_evidence():
    case = CASES["CASE-SYN-018-K"]
    marker = "PolicyLens | Synthetic evaluation material Page 3"
    original = case["expected_criteria"][1]["citation"]["excerpt"]
    for text in (marker, f"{marker} {original} The report is unconfirmed."):
        result, _ = replay(case, observation=text)
        assert result["recommendation"] == "manual_review"


@pytest.mark.parametrize("number", range(1, 6))
def test_portal_disclaimer_does_not_negate_request(number):
    from app.services.analysis.pipeline import analyze_case

    case = CASES[f"CASE-SYN-{number:03}-EDGE01"]
    pdf = DATA.parent / case["attachment"]
    trace = []
    result = analyze_case(
        case={"id": "portal-id", "plan_id": case["plan_id"], "service_code": case["service_code"]},
        documents=[{"id": "portal-doc", "data": pdf.read_bytes(), "version": 1, "kind": "portal"}],
        model=GoldModel(case), decision_trace=trace,
    )
    assert "Synthetic data for evaluation only" in result["criteria"][0]["citation"]["excerpt"]
    assert trace[0]["reason"] == "unchanged"
    assert result["recommendation"] == "approve"


def test_disclaimer_does_not_hide_clinical_only():
    from app.services.analysis.evidence import validate_path

    policy = POLICIES["SYN-001"]
    rule = policy.criteria[0]
    quote = ("Synthetic data for evaluation only CASE-SYN-001-EDGE01 Clinician request note "
             "Requested service: Lumbar MRI only if symptoms worsen.")
    passage = Passage("P1", "doc", 1, quote)
    finding = Finding(criterion_id=rule.id, passage="P1", excerpt=quote, result="met")
    outcome = validate_path(policy, rule, rule.text, [passage], finding, duplicate=False)
    assert outcome.reason == "ambiguous_negation"
