"""Deterministic regressions for citation handling and application of coverage criteria."""

from pathlib import Path

from app.analysis import Finding, Findings, _validate, analyze_case
from app.policy_search import Passage, load_policies

DATASET = Path(__file__).resolve().parents[2] / "dataset" / "synthetic_policies"
POLICY = next(policy for policy in load_policies() if policy.id == "SYN-001")


def test_model_cannot_cite_a_passage_from_another_criterion():
    request = Passage("P1", "doc-a", 1, "Requested service: Lumbar MRI.")
    treatment = Passage("P2", "doc-a", 2, "Conservative care ran for six weeks.")
    documentation = Passage("P3", "doc-a", 3, "Included supporting document: conservative care summary.")
    findings = Findings(findings=[
        Finding(criterion_id=POLICY.criteria[0].id, result="met", passage="P1", excerpt=request.text),
        Finding(criterion_id=POLICY.criteria[1].id, result="met", passage="P1", excerpt=request.text),
        Finding(criterion_id=POLICY.criteria[2].id, result="met", passage="P3", excerpt="A fabricated source."),
    ])
    review = _validate(POLICY, findings, [[request], [treatment], [documentation]])
    assert [criterion["result"] for criterion in review] == ["met", "unclear", "unclear"]
    assert review[0]["citation"] == {"document_id": "doc-a", "page": 1, "excerpt": request.text}
    assert all(item["citation"] is None for item in review[1:])


class StubClinicalModel:
    total_calls = 0

    def embed(self, texts, **settings):
        self.total_calls += 1
        return [[0.25, 0.75] for _ in texts]

    def generate(self, schema, **options):
        self.total_calls += 1
        excerpts = [
            "Requested service: Lumbar MRI.",
            "The note documents six completed weeks of conservative care for this episode.",
            "Included supporting document: conservative care summary.",
        ]
        assessments = []
        for criterion, excerpt in zip(options["payload"]["criteria"], excerpts, strict=True):
            assert criterion["policy_excerpts"]
            passage = next(item for item in criterion["evidence"] if excerpt in item["text"])
            assessments.append(Finding(
                criterion_id=criterion["criterion_id"], result="met",
                passage=passage["passage"], excerpt=excerpt,
            ))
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


def test_no_policy_means_manual_review():
    result = analyze_case(case={"id": "synthetic-example", "service_code": "UNKNOWN"}, documents=[])
    assert result["recommendation"] == "manual_review"
    assert result["policy"] is None
    assert "applicable_policy" in result["missing_fields"]
    assert result["model_calls"] == 0
