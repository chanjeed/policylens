from evals.run_retrieval import metrics


def test_multi_page_partial_credit_and_cutoff():
    row = metrics([2, 1, 3, 4, 0], [0, 1])
    assert row["top1"] == 0
    assert row["recall4"] == .5
    assert 0 < row["ndcg4"] < .5
    assert metrics([1, 0, 2], [0, 1]) == dict(top1=1, recall4=1, ndcg4=1)
