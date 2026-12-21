"""Deterministic regressions for citation handling and application of coverage criteria."""

from dataclasses import replace
from datetime import date
from app.core.paths import ROOT

import pytest

from app.services.analysis.assessment import Finding, Findings, Selections, evidence_sources, resolve_selections
from app.services.analysis.clinical_rules import check_evidence, evaluate_support
from app.services.analysis.clinical_summary import clinical_summary, selected_excerpts
from app.services.analysis.pipeline import analyze_case
from app.services.analysis.review import finalize_review, validate_criteria
from app.services.policies.search import Passage, load_policies, rank_passages

DATASET = ROOT / "dataset" / "synthetic_policies"
POLICY = next(policy for policy in load_policies() if policy.id == "SYN-001")


def review_met_quote(rule, quote, alternatives=()):
    criterion = replace(POLICY.criteria[1], text=rule, any_of=alternatives)
    policy = replace(POLICY, criteria=(criterion,))
    source = Passage("P1", "doc", 1, quote)
    finding = Finding(criterion_id=criterion.id + ("-1" if alternatives else ""), result="met",
                      passage="P1", excerpt=quote)
    result = {"review_flags": [], "missing_fields": [], "recommendation": "manual_review"}
    return finalize_review(result, policy, Findings(findings=[finding]), [[source]])


@pytest.mark.parametrize("quote", [
    "The wound was measured at the initial visit and at the follow-up visit.",
    "The wound was measured at 2 visits.",
    "Wound dimensions were recorded at two separate visits.",
    "Wound dimensions were recorded at the day 0 visit and again at the day 14 review.",
])
def test_equivalent_visit_counts(quote):
    result = review_met_quote("The note documents that the wound was measured at two visits.", quote)
    assert result["recommendation"] == "approve"
    assert result["criteria"][0]["citation"]["excerpt"] == quote


@pytest.mark.parametrize("quote", [
    "The wound was measured at one visit.",
    "The wound was measured at the initial visit only.",
    "The wound was measured once. The follow-up visit is scheduled.",
    "The wound was not measured at two visits.",
    "The wound was measured at two visits during a prior episode.",
    "Two measurements of the wound were recorded at one visit.",
    "The wound was measured at the day 1 visit and at the day 1 review.",
])
def test_visit_count_requires_support_despite_positive_model_result(quote):
    outcome = review_met_quote("Wound measured at two visits.", quote)
    assert outcome["recommendation"] == "manual_review"


@pytest.mark.parametrize("duration,expected", [
    ("five weeks", "manual_review"), ("5 completed weeks", "manual_review"),
    ("5 to 6 weeks", "manual_review"), ("less than six weeks", "manual_review"),
    ("six days", "manual_review"), ("6 weeks", "approve"), ("eight weeks", "approve"),
])
def test_duration_on_standalone_and_alternative_paths(duration, expected):
    rule = "At least six completed weeks of conservative care."
    quote = f"Conservative care continued for {duration}."
    for alternatives in ((), (rule, "A new motor deficit.")):
        assert review_met_quote(rule, quote, alternatives)["recommendation"] == expected


@pytest.mark.parametrize("quote,other,denied", [
    ("There is no new or progressive rash.", "", True),
    ("The clinician reports that there is no new or progressive rash.", "", True),
    ("The note documents two completed days of therapy and explicitly states that "
     "there is no new or progressive rash.", "", True),
    ("There is no new rash.", "", False),
    ("There is no new or progressive rash today, but findings are disputed.", "", False),
    ("It is uncertain whether there is no new or progressive rash.", "", False),
    ("A previous episode had no new or progressive rash.", "", False),
    ("There is no new or progressive rash.", "A new rash is documented.", False),
    ("A new or progressive rash is present.", "", False),
])
def test_only_direct_uncontested_denial_can_reverse_an_alternative(quote, other, denied):
    path = "A new or progressive rash for the current episode."
    criterion = replace(POLICY.criteria[1], any_of=("At least three days of therapy.", path))
    passages = [Passage("P1", "doc", 1, quote), Passage("P2", "doc", 2, other)]
    outcome = evaluate_support(POLICY, criterion, path, quote, "met", passages)
    assert (outcome == ("not_met", "evidence_conflict")) == denied


def test_one_meaningful_shared_word_is_sufficient_but_an_unrelated_quote_is_not():
    rule = "The note specifies a measurable mobility goal."
    assert review_met_quote(rule, "The goal is to walk 100 meters independently.")["recommendation"] == "approve"
    assert review_met_quote(rule, "The note includes a phone number.")["recommendation"] == "manual_review"


@pytest.mark.parametrize("quote,expected", [
    ("Observed instruction was completed and the patient still could not use the handheld device reliably.", "approve"),
    ("After completing supervised instruction, the patient could not reliably demonstrate use of the handheld device.", "approve"),
    ("The patient could not use the handheld device reliably.", "manual_review"),
    ("Observed instruction was not completed and the patient could not use the handheld device reliably.", "manual_review"),
    ("Observed instruction was completed and the patient could not use the handheld device reliably. Later successful.", "manual_review"),
])
def test_device_difficulty_needs_explicit_context(quote, expected):
    rule = "The note documents difficulty using an existing handheld device after observed instruction."
    assert review_met_quote(rule, quote)["recommendation"] == expected
    assert review_met_quote("Successful handheld device use.", quote)["recommendation"] == "manual_review"


@pytest.mark.parametrize("order_text", [
    "Requested service: Occupational therapy.",
    "Requested procedure: Ultrasound only if symptoms persist.",
])
def test_request_field_has_a_separate_verbatim_source(order_text):
    fields = "Plan ID: PLAN-A\nDiagnosis codes: Z01.0"
    raw = f"{fields}\n{order_text}"
    passage = Passage("P1", "doc", 2, " ".join(raw.split()))
    sources = evidence_sources([passage], {("doc", 2): raw})
    assert sources == {"P1S1": ("P1", " ".join(fields.split())), "P1S2": ("P1", order_text)}


@pytest.mark.parametrize("raw", [
    "Prior episode only\nRequested service: Ultrasound.",
    "Service code: US\nRequested service: Ultrasound\nonly if symptoms recur.",
    "Diagnosis codes: Z01.0\nRequested service: Ultrasound. Order withdrawn.",
])
def test_request_keeps_context_and_contradictions(raw):
    passage = Passage("P1", "doc", 2, " ".join(raw.split()))
    sources = evidence_sources([passage], {("doc", 2): raw})
    assert any("Ultrasound" in quote and ("only" in quote or "withdrawn" in quote)
               for _, quote in sources.values())


def test_observation_heading_preserves_device_evidence():
    quote = "Observed instruction was completed and the patient still could not use the handheld device reliably."
    raw = f"Request received.\nRecorded observation\n{quote}"
    passage = Passage("P1", "doc", 1, " ".join(raw.split()))
    excerpt = evidence_sources([passage], {("doc", 1): raw})["P1S2"][1]
    rule = "Difficulty using an existing handheld device after observed instruction."
    assert review_met_quote(rule, excerpt)["recommendation"] == "approve"
    assert review_met_quote(rule, "Unconfirmed observation " + quote)["recommendation"] == "manual_review"


def test_resting_measurement_count_is_not_a_visit_count():
    rule = "Two qualifying measurements obtained at rest."
    quote = "The two resting observations from initial and repeat measurements were qualifying."
    assert review_met_quote(rule, quote)["recommendation"] == "approve"
    assert review_met_quote(rule, "Two visits and one qualifying measurement.")["recommendation"] == "manual_review"


def test_grounded_quote_alone_does_not_establish_current_request():
    request, observation, packet = POLICY.criteria
    assert check_evidence(POLICY, request, "Lumbar MRI was not requested.", "met") == "not_met"
    assert check_evidence(POLICY, request, "Requested service: Lumbar MRI.", "not_met") == "unclear"
    assert check_evidence(POLICY, request, "Requested service: Shoulder MRI.", "met") == "unclear"
    assert check_evidence(POLICY, observation, "A prior encounter documents treatment.", "met") == "unclear"
    assert check_evidence(POLICY, packet, "Packet does not include a conservative care summary.", "met") == "not_met"


def test_numbered_sources_preserve_conflict_and_reject_unranked_references():
    raw = "History\nTreatment lasted six weeks.\nAnother note reports only\nfive weeks.\nFollow-up\nPending."
    passage = Passage("P1", "doc", 2, " ".join(raw.split()))
    sources = evidence_sources([passage], {("doc", 2): raw})
    assert sources["P1S1"] == ("P1", "History Treatment lasted six weeks. Another note reports only five weeks.")
    selected = Selections(findings=[
        dict(criterion_id="first", result="unclear", source="P1S1"),
        dict(criterion_id="other", result="met", source="P1S1"),
    ])
    first, other = resolve_selections(selected, {"first": sources, "other": {}}).findings
    assert first.excerpt == sources["P1S1"][1]
    assert other.passage is None and other.excerpt is None


def test_model_cannot_cite_a_passage_from_another_criterion():
    request = Passage("P1", "doc-a", 1, "Requested service: Lumbar MRI.")
    treatment = Passage("P2", "doc-a", 2, "Conservative care ran for six weeks.")
    documentation = Passage("P3", "doc-a", 3, "Included supporting document: conservative care summary.")
    findings = Findings(findings=[
        Finding(criterion_id=POLICY.criteria[0].id, result="met", passage="P1", excerpt=request.text),
        Finding(criterion_id=POLICY.criteria[1].id + "-1", result="met", passage="P1", excerpt=request.text),
        Finding(criterion_id=POLICY.criteria[2].id, result="met", passage="P3", excerpt="A fabricated source."),
    ])
    review = validate_criteria(POLICY, findings, [[request], [treatment], [documentation]])
    assert [criterion["result"] for criterion in review] == ["met", "unclear", "unclear"]
    assert review[0]["citation"] == {"document_id": "doc-a", "page": 1, "excerpt": request.text}
    assert all(item["citation"] is None for item in review[1:])


def test_alternative_requires_verified_evidence_and_all_paths_for_a_negative():
    source = Passage("P1", "doc", 2, "Treatment was not completed. A new motor deficit is documented.")
    standard = Finding(criterion_id="SYN-001-C2-1", result="not_met", passage="P1",
                       excerpt="Treatment was not completed.")
    alternative = Finding(criterion_id="SYN-001-C2-2", result="met", passage="P1",
                          excerpt="A new motor deficit is documented.")

    def outcome(*items):
        return validate_criteria(POLICY, Findings(findings=list(items)), [[], [source], []])[1]

    assert outcome(standard)["result"] == "unclear"
    assert outcome(standard, alternative)["result"] == "met"
    assert outcome(standard, alternative)["citation"]["excerpt"] == alternative.excerpt
    assert outcome(standard, alternative.model_copy(update={"passage": "P2"}))["result"] == "unclear"
    assert outcome(standard, alternative, alternative)["result"] == "unclear"


def test_unresolved_conflict_retains_citation_and_requires_review():
    quote = "Unreconciled reports describe different durations."
    source = Passage("P1", "doc", 1, quote)
    for status in ("met", "not_met"):
        findings = Findings(findings=[
            Finding(criterion_id=f"SYN-001-C2-{path}", result=status, passage="P1", excerpt=quote)
            for path in (1, 2)
        ])
        result = validate_criteria(POLICY, findings, [[], [source], []])[1]
        assert result["result"] == "unclear"
        assert result["citation"]["excerpt"] == quote


class StubClinicalModel:
    total_calls = 0

    def embed(self, texts, **settings):
        self.total_calls += 1
        return [[0.25, 0.75] for _ in texts]

    def generate(self, schema, **options):
        self.total_calls += 1
        criteria = options["payload"]["criteria"]
        rules_by_id = {item["criterion_id"]: item["rule"] for item in criteria}
        for index, rule in enumerate(POLICY.criteria[1].any_of, 1):
            assert rules_by_id[f"SYN-001-C2-{index}"] == rule
        excerpts = [
            "Requested service: Lumbar MRI.",
            "The note documents six completed weeks of conservative care for this episode.",
            None,
            "Included supporting document: conservative care summary.",
        ]
        assessments = []
        for criterion, excerpt in zip(criteria, excerpts, strict=True):
            assert "policy_excerpts" not in criterion
            if excerpt is None:
                assessments.append(dict(criterion_id=criterion["criterion_id"], result="unclear", source="NONE"))
                continue
            source = next(key for key, text in criterion["evidence"].items() if excerpt in text)
            assessments.append(dict(criterion_id=criterion["criterion_id"], result="met", source=source))
        return schema(findings=assessments)


def test_worker_analyzes_pdf_and_uses_versioned_policy(monkeypatch):
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    case = {"id": "synthetic-example", "plan_id": "DEMO-HEALTH", "service_code": "SYN-SVC-001"}
    path = DATASET / "evaluation" / "attachments" / "CASE-SYN-001-A.pdf"
    documents = [{"id": "doc-a", "filename": path.name, "data": path.read_bytes(), "version": 1}]
    result = analyze_case(case=case, documents=documents, model=StubClinicalModel())
    assert result["recommendation"] == "approve"
    assert result["policy"]["id"] == "SYN-001"
    assert result["policy"]["version"] == "1"
    assert result["model_calls"] == 2
    assert result["clinical_summary"]
    assert all(item["document_id"] == "doc-a" and item["page"] == 1 for item in result["clinical_summary"])
    assert result["retrieval"]["SYN-001-C2"] == [{"document_id": "doc-a", "page": 1, "passage": "P1"}]
    assert all(item["citation"]["page"] == 1 for item in result["criteria"])


def test_summary_only_uses_known_sources_visible_in_masked_pdf():
    source = {"document_id": "a", "page": 2, "text": "Pain persists."}
    evidence = [[Passage("P1", "a", 2, source["text"])]]
    selected = selected_excerpts(["P1S1", "invented"], [source], evidence)
    assert selected == [source]
    result = {"pages": [source]}
    assert clinical_summary(result, selected * 2) == [source]
    assert not clinical_summary(result, [dict(source, page=1), dict(source, text="Resolved.")])
    assert not clinical_summary(dict(result, review_flags=["document_instruction_blocked"]), selected)
    note = dict(source, text="Clinical findings: Pain persists.")
    assert clinical_summary({"pages": [note]}) == [note]


def test_no_attachments_leaves_criteria_unclear_without_model_calls():
    model = StubClinicalModel()
    result = analyze_case(case={"service_code": "SYN-SVC-001"}, documents=[], model=model)
    assert result["recommendation"] == "manual_review"
    assert result["missing_fields"] == ["attachments"]
    assert [item["result"] for item in result["criteria"]] == ["unclear"] * len(POLICY.criteria)
    assert result["model_calls"] == model.total_calls == 0


def test_new_edition_does_not_reactivate_a_removed_code():
    old = replace(POLICY, effective_date=date(2025, 1, 1), service_codes=("OLD",))
    new = replace(POLICY, version="2", effective_date=date(2025, 3, 1), service_codes=("NEW",))

    def selected(code, received):
        case = {"service_code": code, "received_at": received, "plan_id": old.plan_id}
        return analyze_case(case=case, documents=[], policies=(old, new))["policy"]

    assert selected("OLD", "2025-02-28")["version"] == old.version
    assert selected("OLD", "2025-03-01") is None
    assert selected("new", "2025-03-01")["version"] == new.version


def test_default_bm25_keeps_vector_matches(monkeypatch):
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    passages = [Passage("P1", "doc", 1, "therapy"), Passage("P2", "doc", 2, "rehabilitation")]

    def embed(texts):
        return [[1.0, 0.0], [0.0, 1.0], [1.0, 0.0]]

    assert rank_passages(["therapy"], passages, embed) == [passages]


def test_no_policy_means_manual_review():
    result = analyze_case(case={"id": "synthetic-example", "service_code": "UNKNOWN"}, documents=[])
    assert result["recommendation"] == "manual_review"
    assert result["policy"] is None
    assert "applicable_policy" in result["missing_fields"]
    assert result["model_calls"] == 0
