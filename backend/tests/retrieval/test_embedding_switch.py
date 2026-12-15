"""Offline coverage of the model boundary shared by analysis, index and admin search."""

from datetime import timedelta
from hashlib import sha256

import pytest
from sqlalchemy import select

from app.libs.ai import embedding
from app.services.analysis.passages import PASSAGE_LENGTH
from app.services.analysis.pipeline import analyze_case
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.database.models import PolicyChunk, PolicyVersion
from app.libs.ocr import SourcePage
from app.observability.telemetry import span
from app.services.policies.index import index_status, process_index_once, profile
from app.services.policies.search import embedding_functions, load_policies


@pytest.mark.parametrize("revision", ["", "main", "v1.0", "a" * 39, "z" * 40])
def test_offline_load_rejects_unpinned_revision(tmp_path, revision):
    with pytest.raises(AnalysisUnavailable, match="immutable"):
        embedding.load(tmp_path, revision)


@pytest.mark.parametrize("cross", [True, False])
def test_offline_checkpoint_uses_same_revision_for_both_loaders(monkeypatch, tmp_path, cross):
    import sys
    from unittest.mock import Mock

    library = Mock()
    monkeypatch.setitem(sys.modules, "transformers", library)
    revision = "b" * 40
    embedding.load(tmp_path, revision, cross)
    library.AutoTokenizer.from_pretrained.assert_called_once_with(tmp_path, revision=revision, local_files_only=True)
    factory = library.AutoModelForSequenceClassification if cross else library.AutoModel
    factory.from_pretrained.assert_called_once_with(
        tmp_path, revision=revision, local_files_only=True, use_safetensors=not cross, weights_only=True,
    )


@pytest.fixture
def calls(monkeypatch, tmp_path):
    observed = []

    class Encoder:
        def encode(self, texts, *, query):
            observed.append((query, texts))
            if query:
                return [[1., 0.] for _ in texts]
            # A raw dot product would incorrectly prefer the first page.
            return [[8., 8.] if "history" in text else [.5, 0.] for text in texts]

    for name in ("minilm", "bge", "medcpt-query", "medcpt-article"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "revision").write_text("a" * 40)
    monkeypatch.setenv("POLICYLENS_MODEL_DIR", str(tmp_path))
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("POLICYLENS_EMBED_BACKEND", "medcpt")
    monkeypatch.setattr(embedding, "get_encoder", lambda model: Encoder())
    monkeypatch.setattr(OllamaClient, "embed", lambda *args, **kwargs: pytest.fail("Unexpected Ollama embedding"))
    return observed


def test_policy_preview_index_and_rollback(sessions, user, calls, monkeypatch, tmp_path, exporter):
    with sessions.begin() as db:
        row = PolicyVersion(filename="demo.pdf", data=b"", definition={}, status="published",
                            pages=["medical history", "referral sample@example.org"])
        db.add(row)
    admin = user("systemadmin")

    def search():
        response = admin.post(f"/api/policies/{row.id}/search", json={"query": "recovery"})
        assert response.status_code == 200
        assert response.json()["hits"][0]["page"] == 2
        return response.json()["mode"]

    assert search() == "Hybrid"
    assert [query for query, _ in calls] == [True, False]
    assert "sample@example.org" not in str(calls)
    calls.clear()
    assert process_index_once(sessions)
    assert search() == "Hybrid · saved index"
    assert [query for query, _ in calls] == [False, True]
    traces = exporter.get_finished_spans()
    assert [(s.name, s.attributes["status"]) for s in traces if s.parent is None] == [
        ("rag.search", "on_demand"), ("rag.index", "ready"), ("rag.search", "indexed"),
    ]
    parents = {s.context.span_id: s.name for s in traces}
    assert {parents[s.parent.span_id] for s in traces if s.name == "embedding.batch"} == {
        "rag.rank", "rag.index", "rag.search",
    }
    assert any(s.name == "rag.lookup" and s.attributes["status"] == "hit" for s in traces)
    assert all(not any(value in s.to_json() for value in ("recovery", "medical history", "sample@example.org"))
               for s in traces)
    assert "sample@example.org" not in str(calls)
    first = profile()
    monkeypatch.setenv("POLICYLENS_EMBED_BACKEND", "bge")
    with sessions() as db:
        assert index_status(db, row) == "queued"
    assert process_index_once(sessions)
    with sessions() as db:
        assert set(db.scalars(select(PolicyChunk.profile))) == {first, profile()}
    monkeypatch.setenv("POLICYLENS_EMBED_BACKEND", "medcpt")
    assert not process_index_once(sessions)
    assert search() == "Hybrid · saved index"
    (tmp_path / "medcpt-article" / "revision").write_text("b" * 40)
    with sessions() as db:
        assert index_status(db, row) == "queued"


def test_missing_revision_keeps_keyword_preview(sessions, user, monkeypatch, tmp_path, exporter):
    monkeypatch.setenv("POLICYLENS_EMBED_BACKEND", "bge")
    monkeypatch.setenv("POLICYLENS_MODEL_DIR", str(tmp_path))
    with sessions.begin() as db:
        row = PolicyVersion(filename="demo.pdf", data=b"", definition={}, status="published", pages=["referral"])
        db.add(row)
    assert not process_index_once(sessions)
    admin = user("systemadmin")
    path = f"/api/policies/{row.id}"
    assert admin.get(path).json()["index_status"] == "retrying"
    result = admin.post(path + "/search", json={"query": "referral"}).json()
    assert result["mode"] == "Keyword only · hybrid search unavailable"
    assert result["hits"] == [{"page": 1, "text": "referral"}]
    search, = [s for s in exporter.get_finished_spans() if s.name == "rag.search"]
    assert search.attributes["status"] == "fallback"


def test_legacy_profile_unchanged(monkeypatch):
    monkeypatch.delenv("POLICYLENS_EMBED_BACKEND", raising=False)
    monkeypatch.setenv("POLICYLENS_EMBED_MODEL", "all-minilm")
    assert profile() == f"v1:{PASSAGE_LENGTH}:" + sha256(b"all-minilm").hexdigest()


def test_analysis_masks_and_audits_both_roles(calls, monkeypatch, exporter):
    audits = []
    model = OllamaClient()
    monkeypatch.setattr(model, "generate", lambda schema, **kwargs: schema(findings=[]))
    policy = next(p for p in load_policies() if p.id == "SYN-001")
    note = SourcePage(1, f"referral case-identifier on {policy.effective_date}", 1, "embedded")
    with span("case.analysis"):
        review = analyze_case(
            case={"id": "case-identifier", "service_code": policy.service_codes[0], "plan_id": policy.plan_id,
                  "received_at": (policy.effective_date + timedelta(days=1)).isoformat()},
            documents=[{"id": "clinical", "data": b"synthetic", "filename": "note.pdf"}],
            reader=lambda data, **kwargs: [note], model=model, audit=audits.append,
        )
    traces = exporter.get_finished_spans()
    assert len({s.context.trace_id for s in traces}) == 1
    retrieval, = [s for s in traces if s.name == "rag.retrieve"]
    assert retrieval.attributes["status"] == "on_demand"
    assert all("case-identifier" not in s.to_json() and "note.pdf" not in s.to_json() for s in traces)
    assert review["policy_search"] == "on_demand"
    assert calls[0][0] and calls[1] == (False, ["referral [redacted] on day -1"])
    assert calls[-1][0] is False
    assert len(audits) == len(calls) == review["model_calls"]
    assert all(e["stage"] == "embedding" and e["status"] == "complete" for e in audits)
    assert "referral" not in str(audits)


@pytest.mark.parametrize("failure", [False, True])
def test_rerank_only_masked_clinical_candidates(calls, monkeypatch, failure):
    audits = []
    model = OllamaClient()
    monkeypatch.setenv("POLICYLENS_RERANKER", "medcpt")
    monkeypatch.setattr(model, "generate", lambda schema, **kwargs: schema(findings=[]))
    policy = next(p for p in load_policies() if p.id == "SYN-001")
    pages = [SourcePage(i, f"referral case-identifier form {i}", 1, "embedded") for i in range(1, 8)]

    def reverse(query, texts, indices):
        assert len(texts) == 6 and all("[redacted]" in t and "case-identifier" not in t for t in texts)
        if failure:
            raise AnalysisUnavailable("offline")
        return indices[::-1]

    monkeypatch.setattr(embedding, "rerank", reverse)
    def review():
        return analyze_case(
            case={"id": "case-identifier", "service_code": policy.service_codes[0], "plan_id": policy.plan_id,
                  "received_at": policy.effective_date.isoformat()},
            documents=[{"id": "clinical", "data": b"synthetic", "filename": "note.pdf"}],
            reader=lambda data, **kwargs: pages, model=model, audit=audits.append,
        )

    if failure:
        with pytest.raises(AnalysisUnavailable):
            review()
        assert audits[-1]["status"] == "unavailable"
    else:
        result = review()
        assert all([p["page"] for p in row] == [6, 5, 4, 3] for row in result["retrieval"].values())
        assert len([a for a in audits if a["stage"] == "reranking"]) == len(policy.criteria)
    assert "referral" not in str(audits)


def test_failed_call_audited_without_text(monkeypatch):
    audits = []

    class Offline:
        def encode(self, texts, *, query):
            assert texts == ["[redacted]"]
            raise AnalysisUnavailable("Offline")

    monkeypatch.setattr(embedding, "get_encoder", lambda model: Offline())
    model = OllamaClient(audit=audits.append)
    _, query = embedding_functions(model, identifiers=("private-keyword",))
    with pytest.raises(AnalysisUnavailable, match="Offline"):
        query(["private-keyword"])
    assert len(audits) == model.total_calls == 1
    assert audits[0]["status"] == "unavailable"
    assert "private-keyword" not in str(audits)
