"""Analyze one document version and prepare a recommendation for a human reviewer."""

from collections.abc import Callable

from app.libs.ai.model_client import Audit, OllamaClient
from app.libs.ocr import SourcePage, read_pdf
from app.services.analysis import pipeline
from app.services.analysis.assessment import Findings
from app.workflows._compat import worker_entrypoint
from app.services.policies.search import Passage, Policy


def analyze_case(
    *,
    case: dict,
    documents: list[dict],
    audit: Audit | None = None,
    search_mode: str = "bm25",
    model: OllamaClient | None = None,
    reader: Callable[..., list[SourcePage]] = read_pdf,
    policies: tuple[Policy, ...] | None = None,
    read_policy_pages: Callable[[str], list[str]] | None = None,
    read_policy_index: Callable[..., list[list[Passage]] | None] | None = None,
    decision_trace: list[dict] | None = None,
) -> dict:
    """Prepare a recommendation for human review. This workflow never signs a decision."""
    review = pipeline.prepare_review(case, documents, reader, policies)
    policy, result = review.policy, review.result
    if policy is None:
        return result

    passages = pipeline.review_passages(review.pages, result["review_flags"])
    if not passages:
        return pipeline.review_without_evidence(result, policy, decision_trace)

    model = model or OllamaClient(audit=audit)
    retrieval = pipeline.retrieve_evidence(
        review, policy, passages, model, audit, search_mode,
        read_policy_pages=read_policy_pages, read_policy_index=read_policy_index,
    )
    pipeline.record_retrieval(result, policy, retrieval)

    if retrieval.policy_search is None:
        # No clinical match. Still validate and build the review summary.
        findings = Findings(findings=[])
    elif retrieval.ranked_rules is None:
        result["review_flags"].append("policy_pages_require_manual_review")
        return pipeline.review_without_evidence(result, policy, decision_trace)
    else:
        findings = pipeline.assess_evidence(
            review, policy, retrieval.evidence, retrieval.ranked_rules, model, audit,
            documents=documents, reader=reader,
        )

    return pipeline.finalize_analysis(
        review, policy, findings, retrieval.evidence, model.total_calls, decision_trace,
    )


_DEFAULT_ANALYZER = analyze_case


def worker_analyzer() -> Callable[..., dict]:
    return worker_entrypoint(analyze_case, _DEFAULT_ANALYZER, pipeline)
