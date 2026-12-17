"""Run from repo root with PYTHONPATH=backend python -m evals.compare_retrieval."""

import json
from datetime import datetime, timezone
from statistics import mean, median
from time import perf_counter

from app.libs.ai.embedding import Encoder, rerank, root
from app.services.policies.search import Passage, bm25, fuse
from app.services.retrieval_quality import top_five
from evals.retrieval_cases import cases


def measure(item, encoder):
    query, pages = item["query"], item["passages"]
    start = perf_counter()
    lexical = bm25(query, pages)
    lexical_ms = (perf_counter() - start) * 1000
    sparse = sorted(range(len(pages)), key=lexical.__getitem__, reverse=True)
    sparse_ms = (perf_counter() - start) * 1000

    start = perf_counter()
    vector, = encoder.encode([query], query=True)
    documents = encoder.encode(pages, query=False)
    scores = [sum(x * y for x, y in zip(vector, doc, strict=True)) for doc in documents]
    dense_ms = (perf_counter() - start) * 1000
    start = perf_counter()
    dense = sorted(range(len(pages)), key=scores.__getitem__, reverse=True)
    ranked_ms = dense_ms + (perf_counter() - start) * 1000

    start = perf_counter()
    passages = [Passage(str(i), "packet", i + 1, page) for i, page in enumerate(pages)]
    hybrid = [int(p.key) for p in fuse(passages, lexical, scores, 6)]
    hybrid_ms = lexical_ms + dense_ms + (perf_counter() - start) * 1000
    start = perf_counter()
    cross = rerank(query, pages, hybrid)
    cross_ms = hybrid_ms + (perf_counter() - start) * 1000
    return {
        "bm25": (sparse, sparse_ms), "medcpt": (dense, ranked_ms),
        "hybrid": (hybrid, hybrid_ms), "reranked": (cross, cross_ms),
    }


def compare():
    items = [item for item in cases() if item["relevant"]]
    encoder = Encoder("medcpt")
    measure(items[0], encoder)
    results = {}
    for item in items:
        for name, (order, elapsed) in measure(item, encoder).items():
            scores = top_five(order, set(item["relevant"]))
            results.setdefault(name, []).append((scores, elapsed))
    return {
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "questions": len(items),
        "revisions": {part: (root() / part / "revision").read_text().strip()
                      for part in ("medcpt-query", "medcpt-article", "medcpt-cross")},
        "methods": {
            name: {**{key: mean(row[key] for row, _ in rows) for key in rows[0][0]},
                   "median_ms": round(median(ms for _, ms in rows), 4)}
            for name, rows in results.items()
        },
    }


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
