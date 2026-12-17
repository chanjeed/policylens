"""Read-only BM25 benchmark on synthetic chart pages."""

from datetime import datetime
from functools import cache
from math import log2
from pathlib import Path
from statistics import mean

from pydantic import BaseModel

from app.services.policies.search import bm25
from evals.retrieval_cases import cases


class Scores(BaseModel):
    hit: float
    recall: float
    precision: float
    mrr: float
    ndcg: float


class Measurement(Scores):
    median_ms: float


class Methods(BaseModel):
    bm25: Measurement
    medcpt: Measurement
    hybrid: Measurement
    reranked: Measurement


class Comparison(BaseModel):
    measured_at: datetime
    questions: int
    methods: Methods


class RetrievalQuality(Scores):
    questions: int
    excluded: int
    comparison: Comparison | None


def top_five(order: list[int], gold: set[int]) -> dict[str, float]:
    """Binary relevance with one-based ranks and zero credit beyond rank five."""
    ranks = [rank for rank, page in enumerate(order[:5], 1) if page in gold]
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(5, len(gold)) + 1))
    return {
        "hit": float(bool(ranks)),
        "recall": len(ranks) / len(gold),
        "precision": len(ranks) / 5,
        "mrr": 1 / ranks[0] if ranks else 0,
        "ndcg": sum(1 / log2(rank + 1) for rank in ranks) / ideal,
    }


@cache
def retrieval_quality() -> RetrievalQuality:
    items = cases()
    rows = []
    for item in items:
        if not item["relevant"]:
            continue
        scores = bm25(item["query"], item["passages"])
        order = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        rows.append(top_five(order, set(item["relevant"])))
    if not rows:
        raise ValueError("No labelled retrieval questions")
    scores = {key: mean(row[key] for row in rows) for key in rows[0]}
    path = Path(__file__).resolve().parents[2] / "evals" / "retrieval_comparison.json"
    snapshot = Comparison.model_validate_json(path.read_bytes())
    matches = snapshot.questions == len(rows) and snapshot.methods.bm25.model_dump(include=set(scores)) == scores
    return RetrievalQuality(
        questions=len(rows), excluded=len(items) - len(rows),
        comparison=snapshot if matches else None, **scores,
    )
