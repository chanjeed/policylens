"""Deterministic regressions for citation handling and application of coverage criteria."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app.analysis import Finding, Findings, Selections, _check_evidence, _resolve, _sources, _validate, analyze_case
from app.services.policies.search import Passage, load_policies, rank_passages

DATASET = Path(__file__).resolve().parents[2] / "dataset" / "synthetic_policies"
POLICY = next(policy for policy in load_policies() if policy.id == "SYN-001")


def test_grounded_quote_alone_does_not_establish_current_request():
    request, observation, packet = POLICY.criteria
    assert _check_evidence(POLICY, request, "Lumbar MRI was not requested.", "met") == "not_met"
    assert _check_evidence(POLICY, request, "Requested service: Lumbar MRI.", "not_met") == "unclear"
    assert _check_evidence(POLICY, request, "Requested service: Shoulder MRI.", "met") == "unclear"
    assert _check_evidence(POLICY, observation, "A prior encounter documents treatment.", "met") == "unclear"
    assert _check_evidence(POLICY, packet, "Packet does not include a conservative care summary.", "met") == "not_met"


def test_numbered_sources_preserve_conflict_and_reject_unranked_references():
    raw = "History\nTreatment lasted six weeks.\nAnother note reports only\nfive weeks.\nFollow-up\nPending."
    passage = Passage("P1", "doc", 2, " ".join(raw.split()))
    sources = _sources([passage], {("doc", 2): raw})
    assert sources["P1S1"] == ("P1", "History Treatment lasted six weeks. Another note reports only five weeks.")
    selected = Selections(findings=[
        dict(criterion_id="first", result="unclear", source="P1S1"),
        dict(criterion_id="other", result="met", source="P1S1"),
    ])
    first, other = _resolve(selected, {"first": sources, "other": {}}).findings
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
    review = _validate(POLICY, findings, [[request], [treatment], [documentation]])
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
        return _validate(POLICY, Findings(findings=list(items)), [[], [source], []])[1]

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
        result = _validate(POLICY, findings, [[], [source], []])[1]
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
        excerpts_by_id = {item["criterion_id"]: item["policy_excerpts"] for item in criteria}
        for index, rule in enumerate(POLICY.criteria[1].any_of, 1):
            assert excerpts_by_id[f"SYN-001-C2-{index}"] == [rule]
        excerpts = [
            "Requested service: Lumbar MRI.",
            "The note documents six completed weeks of conservative care for this episode.",
            None,
            "Included supporting document: conservative care summary.",
        ]
        assessments = []
        for criterion, excerpt in zip(criteria, excerpts, strict=True):
            assert criterion["policy_excerpts"]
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
    assert result["model_calls"] == 3
    assert result["retrieval"]["SYN-001-C2"] == [{"document_id": "doc-a", "page": 1}]
    assert all(item["citation"]["page"] == 1 for item in result["criteria"])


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


def test_bm25_skips_term_overlap_and_keeps_vector_matches(monkeypatch):
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    passages = [Passage("P1", "doc", 1, "therapy"), Passage("P2", "doc", 2, "rehabilitation")]

    def embed(texts):
        return [[1.0, 0.0], [0.0, 1.0], [1.0, 0.0]]

    with patch("app.services.policies.search._term_overlap") as overlap:
        assert rank_passages(["therapy"], passages, embed, mode="bm25") == [passages]
        overlap.assert_not_called()


def test_no_policy_means_manual_review():
    result = analyze_case(case={"id": "synthetic-example", "service_code": "UNKNOWN"}, documents=[])
    assert result["recommendation"] == "manual_review"
    assert result["policy"] is None
    assert "applicable_policy" in result["missing_fields"]
    assert result["model_calls"] == 0
