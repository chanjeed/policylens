"""Rank sanitized patient passages against the selected policy criteria."""

import os
from time import perf_counter

from app.libs.ai import embedding
from app.observability.telemetry import span
from app.libs.ai.model_client import AnalysisUnavailable, Audit, OllamaClient
from app.services.policies.search import Passage, Policy, embedding_functions, rank_passages
from ...privacy import sanitize_text


def _criterion_queries(policy: Policy) -> list[str]:
    """Build one clinical query per registered criterion, in definition order."""
    return [
        f"{policy.title}. {criterion.text} {' '.join(criterion.required_documents)}"
        for criterion in policy.criteria
    ]


def retrieve(
    policy: Policy,
    passages: list[Passage],
    *,
    model: OllamaClient,
    identifiers: tuple[str, ...],
    reference: str | None,
    titles: tuple[str, ...],
    audit: Audit | None,
    search_mode: str,
) -> list[list[Passage]]:
    """Search only the patient documents supplied for this review."""
    queries = _criterion_queries(policy)
    embed, embed_queries = embedding_functions(
        model, identifiers=identifiers, reference_date=reference, recognized_titles=titles, audit=audit,
    )
    reranker = os.getenv("POLICYLENS_RERANKER", "off")
    if reranker not in {"off", "medcpt"}:
        raise AnalysisUnavailable("Unsupported evidence reranker.")
    evidence = rank_passages(
        queries, passages, embed, embed_queries=embed_queries, mode=search_mode,
        limit=6 if reranker == "medcpt" else 4,
    )
    if reranker == "medcpt":
        _rerank_evidence(queries, evidence, model, identifiers, reference, titles, audit)
    return evidence


def _rerank_evidence(
    queries: list[str], evidence: list[list[Passage]], model: OllamaClient,
    identifiers: tuple[str, ...], reference: str | None, titles: tuple[str, ...], audit: Audit | None,
) -> None:
    """Replace each nonempty clinical shortlist with the first four MedCPT results."""
    for i, (query, candidates) in enumerate(zip(queries, evidence, strict=True)):
        if not candidates:
            continue
        started = perf_counter()
        status = "unavailable"
        model.total_calls += 1
        try:
            masked = sanitize_text(query, identifiers, reference, recognized_titles=titles)
            with span("rag.rerank", input_count=len(candidates)):
                order = embedding.rerank(masked, [p.text for p in candidates], list(range(len(candidates))))
            evidence[i] = [candidates[j] for j in order[:4]]
            status = "complete"
        finally:
            if audit:
                audit({"stage": "reranking", "status": status, "input_count": len(candidates),
                       "elapsed_ms": round((perf_counter() - started) * 1000)})
