"""Rank sanitized clinical evidence and restrict rule retrieval to the selected policy."""

import os
from collections.abc import Callable
from time import perf_counter
from typing import NamedTuple

from app.libs.ai import embedding
from app.observability.telemetry import span
from app.libs.ai.model_client import AnalysisUnavailable, Audit, OllamaClient
from app.services.policies.search import Passage, Policy, embedding_functions, rank_passages, rank_with_queries
from ...privacy import sanitize_text
from .passages import MAX_PASSAGES, load_rules, rule_page_numbers


class Retrieval(NamedTuple):
    evidence: list[list[Passage]]
    ranked_rules: list[list[Passage]] | None
    policy_search: str | None


def _criterion_queries(policy: Policy) -> list[str]:
    """Use the same query and criterion order for clinical and policy search."""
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
    read_policy_pages: Callable[[str], list[str]] | None,
    read_policy_index: Callable[..., list[list[Passage]] | None] | None,
) -> Retrieval:
    """Find clinical evidence first. Only then look up rules in the selected edition."""
    queries = _criterion_queries(policy)
    embed, embed_queries = embedding_functions(
        model, identifiers=identifiers, reference_date=reference, recognized_titles=titles, audit=audit,
    )
    reranker = os.getenv("POLICYLENS_RERANKER", "off")
    if reranker not in {"off", "medcpt"}:
        raise AnalysisUnavailable("Unsupported evidence reranker.")
    evidence, query_vectors = rank_with_queries(
        queries, passages, embed, embed_queries=embed_queries, mode=search_mode,
        limit=6 if reranker == "medcpt" else 4,
    )
    if reranker == "medcpt":
        _rerank_evidence(queries, evidence, model, identifiers, reference, titles, audit)
    if not any(evidence):
        return Retrieval(evidence, None, None)

    if policy.record_id and read_policy_index:
        allowed = rule_page_numbers(policy)
        ranked_rules = read_policy_index(
            policy.record_id, queries, query_vectors, pages=allowed, mode=search_mode, limit=MAX_PASSAGES,
        )
        if ranked_rules is not None:
            return Retrieval(evidence, ranked_rules, "indexed")

    # An empty indexed result is valid. Only a missing index triggers on-demand search.
    rules = load_rules(policy, read_policy_pages)
    if not rules or len(rules) > MAX_PASSAGES:
        return Retrieval(evidence, None, "on_demand")
    ranked_rules = rank_passages(
        queries, rules, embed, embed_queries=embed_queries, mode=search_mode, limit=len(rules),
    )
    return Retrieval(evidence, ranked_rules, "on_demand")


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
