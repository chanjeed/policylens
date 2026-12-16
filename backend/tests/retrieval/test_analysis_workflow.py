"""Offline contracts for clinical search, policy lookup and model inputs."""

from datetime import date
from unittest.mock import Mock, call

import pytest

from app.services.analysis import retrieval
from app.services.analysis.assessment import INSTRUCTIONS, PATH_INSTRUCTIONS, Selections, assess_criteria
from app.services.analysis.passages import policy_passages
from app.services.policies.search import Criterion, Passage, Policy, rank_with_queries


def test_postgres_ranking_sends_only_vectors_and_combines_bm25(monkeypatch):
    from unittest.mock import MagicMock
    from app.services.policies.search import rank_passages

    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "postgresql://")
    engine = MagicMock()
    monkeypatch.setattr("app.database.session.engine", lambda: engine)
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.all.return_value = [(0, 0.0), (1, 0.8)]
    passages = [Passage("a", "doc", 1, "therapy"), Passage("b", "doc", 2, "visit")]
    ranks = rank_passages(["therapy"], passages, lambda texts: [[1., 0.]] * len(texts))
    assert ranks == [passages]
    statement, params = connection.execute.call_args.args
    assert set(params) == {"qvec", "vec0", "vec1"}
    assert "embedding <=>" in str(statement)


def test_chunk_boundary_includes_overlap_and_keeps_original_page_number():
    pages = ["ignored", "  " + "word " * 211 + "end"]
    assert policy_passages("doc", pages, {2}) == [
        Passage("P1", "doc", 2, ("word " * 210).strip()),
        Passage("P2", "doc", 2, "word " * 33 + "end"),
    ]


@pytest.mark.parametrize("separate", [False, True])
def test_rank_keeps_batch_order_and_breaks_ties_by_document(monkeypatch, separate):
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    passages = [Passage(str(i), f"doc-{i:02}", 1, f"pain {i}") for i in reversed(range(49))]
    texts = [item.text for item in passages]
    queries = ["pain", "strength"]
    embed = Mock(side_effect=lambda batch: [[1.0]] * len(batch))
    query_embed = Mock(return_value=[[1.0], [1.0]]) if separate else None
    ranked, vectors = rank_with_queries(queries, passages, embed, mode="bm25", embed_queries=query_embed)
    inputs = texts if separate else queries + texts
    assert embed.call_args_list == [call(inputs[:48]), call(inputs[48:])]
    if separate:
        query_embed.assert_called_once_with(queries)
    assert vectors == [[1.0], [1.0]]
    assert ranked == [list(reversed(passages))[:4]] * 2


@pytest.fixture
def policy():
    criterion = Criterion("C", "Symptoms", ("Notes",), 2, (4,), ("Pain", "Weakness"))
    return Policy("p", "1", "plan", "Test", "", (), "", date(2025, 1, 1), "", "",
                  (criterion,), record_id="edition")


@pytest.mark.parametrize("source", [None, "indexed", "on_demand"])
def test_policy_lookup_only_after_clinical_match(monkeypatch, policy, source):
    monkeypatch.setenv("POLICYLENS_DATABASE_URL", "sqlite://")
    monkeypatch.setenv("POLICYLENS_RERANKER", "off")
    embed = Mock(side_effect=lambda batch: [[1.0 if source else 0.0]] * len(batch))
    monkeypatch.setattr(retrieval, "embedding_functions", lambda *args, **kwargs: (embed, None))
    passages = [Passage("P1", "doc", 1, "Pain persists.")]
    index = Mock(return_value=[[]] if source == "indexed" else None)
    pages = Mock(return_value=["excluded", "Symptoms", "excluded", "Notes"])
    result = retrieval.retrieve(policy, passages, model=Mock(), identifiers=(), reference=None,
                                titles=(), audit=None, search_mode="bm25",
                                read_policy_pages=pages, read_policy_index=index)
    assert result.policy_search == source
    assert result.evidence == [passages if source else []]
    assert embed.call_args_list[0] == call(["Test. Symptoms Notes", "Pain persists."])
    assert embed.call_count == (2 if source == "on_demand" else 1)
    if source:
        index.assert_called_once_with("edition", ["Test. Symptoms Notes"], [[1.0]],
                                      pages={2, 4}, mode="bm25", limit=320)
    else:
        index.assert_not_called()
    if source == "on_demand":
        pages.assert_called_once_with("edition")
        assert embed.call_args_list[1] == call(["Test. Symptoms Notes", "Symptoms", "Notes"])
    else:
        pages.assert_not_called()


def test_alternative_paths_send_independent_rules_and_resolve_only_known_ids(policy):
    model = Mock()
    model.generate.return_value = Selections(findings=[
        dict(criterion_id="C-1", result="met", source="P1S1"),
        dict(criterion_id="C-2", result="unclear", source="NONE"),
        dict(criterion_id="other", result="met", source="P1S1"),
    ])
    text = "Pain persists."
    result = assess_criteria(
        policy, [dict(document_id="doc", page=1, text=text)], [[Passage("P1", "doc", 1, text)]],
        [[Passage("R1", "p", 2, "Pain or weakness")]], model=model, identifiers=(),
        reference=None, titles=(), audit=None,
    )
    model.generate.assert_called_once_with(
        Selections, instructions=INSTRUCTIONS + PATH_INSTRUCTIONS,
        payload={"service": "Test", "criteria": [
            dict(criterion_id=key, rule=rule, required_documents=["Notes"],
                 policy_excerpts=[rule], evidence={"P1S1": text})
            for key, rule in [("C-1", "Pain"), ("C-2", "Weakness")]
        ]},
        verified_case=False, identifiers=(), reference_date=None, recognized_titles=(), audit=None,
    )
    assert [(item.criterion_id, item.excerpt) for item in result.findings] == [("C-1", text), ("C-2", None)]
