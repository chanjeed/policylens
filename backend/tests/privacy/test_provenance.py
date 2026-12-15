"""The external route trusts verified content, never a label or filename."""

from dataclasses import replace

from app.core.paths import ROOT
from app.libs.ai import provenance
from app.services.analysis.passages import bundled_policy_passages
from app.services.policies.search import load_policies

_DATASET = ROOT / "dataset"
_FIXTURES = _DATASET / "synthetic_policies"


def test_policy_bytes_are_bound_to_the_reviewed_collections():
    for pattern in ("pdf/*.pdf", "variants/*/*.pdf"):
        files = list(_FIXTURES.glob(pattern))
        assert files
        for path in files:
            data = path.read_bytes()
            assert provenance.trusted_policy(data)
            assert not provenance.trusted_policy(data + b"changed")
    assert not provenance.trusted_policy(b"%PDF-synthetic")
    assert not provenance.trusted_policy(
        (_FIXTURES / "evaluation/attachments/CASE-SYN-001-A.pdf").read_bytes()
    )


def test_assessment_requires_verified_documents_definition_and_ranked_passages():
    fixture = load_policies(_DATASET)[0]
    passage = bundled_policy_passages(_DATASET, fixture)[0]
    rules = [[passage] for _ in fixture.criteria]
    data = (_FIXTURES / "evaluation/attachments/CASE-SYN-001-A.pdf").read_bytes()
    doc = {"id": "demo", "data": data}
    assert provenance.trusted_case([doc], fixture, rules)
    edge = list((_FIXTURES / "evaluation/attachments").glob("*-EDGE*.pdf"))
    assert len(edge) == 50
    for path in edge:
        assert not provenance.trusted_case([{"id": "edge", "data": path.read_bytes()}], fixture, rules)
    published = replace(fixture, record_id="db-id", path="library/db-id")
    assert provenance.trusted_case([doc], published, rules)
    reissue = replace(published, version="1-eval1215")
    assert provenance.trusted_case([doc], reissue, rules)
    assert not provenance.trusted_case([doc], replace(reissue, version="2"), rules)
    assert not provenance.trusted_case([doc], replace(reissue, criteria=()), rules)
    assert not provenance.trusted_case([doc], replace(reissue, record_id=None), rules)
    assert not provenance.trusted_case([doc], reissue, [[replace(passage, text="edited")]])
    assert not provenance.trusted_case([dict(doc, data=data + b"changed")], reissue, rules)

    changed = {**doc, "source": "synthetic", "data": data + b"unverified"}
    assert not provenance.trusted_case([doc, changed], published, rules)
    assert not provenance.trusted_case([], published, rules)
    assert not provenance.trusted_case([doc], replace(published, title="edited"), rules)
    assert not provenance.trusted_case([doc], published, [[replace(passage, text="edited")]])
    assert not provenance.trusted_case([doc], published, [[]])


def test_unverified_collection_cannot_authorize_a_new_file(monkeypatch, tmp_path):
    monkeypatch.setattr(provenance, "_SYNTHETIC", tmp_path)
    directory = tmp_path / "pdf"
    directory.mkdir()
    (directory / "SYN-001.pdf").write_bytes(b"unverified")
    assert not provenance._digests.__wrapped__("pdf/*.pdf")
