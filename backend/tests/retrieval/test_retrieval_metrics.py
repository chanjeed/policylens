from app.services.retrieval_quality import top_five
from evals.run_retrieval import metrics


def test_top_five():
    order = list(range(6))
    assert top_five(order, {0, 1}) == dict(hit=1, recall=1, precision=.4, mrr=1, ndcg=1)
    assert not any(top_five(order, {5}).values())
    row = top_five(order, {1, 4, 5})
    assert row["hit"] == 1 and row["mrr"] == .5
    assert row["precision"] == .4 and row["recall"] == 2 / 3
    assert .477 < row["ndcg"] < .478


def test_retrieval_benchmark(user):
    url = "/api/operations/quality/retrieval"
    assert user("nurse").get(url).status_code == 403
    result = user("systemadmin").get(url).json()
    snapshot = result.pop("comparison")
    assert snapshot["questions"] == result["questions"]
    methods = snapshot["methods"]
    assert set(methods) == {"bm25", "medcpt", "hybrid", "reranked"}
    for scores in methods.values():
        assert scores.pop("median_ms") > 0
        assert all(0 <= value <= 1 for value in scores.values())
    assert result.pop("questions") > 0 and result.pop("excluded") > 0
    assert set(result) == {"hit", "recall", "precision", "mrr", "ndcg"}
    assert methods["bm25"] == result
    assert all(0 <= score <= 1 for score in result.values())


def test_multi_page_partial_credit_and_cutoff():
    row = metrics([2, 1, 3, 4, 0], [0, 1])
    assert row["top1"] == 0
    assert row["recall4"] == .5
    assert 0 < row["ndcg4"] < .5
    assert metrics([1, 0, 2], [0, 1]) == dict(top1=1, recall4=1, ndcg4=1)
