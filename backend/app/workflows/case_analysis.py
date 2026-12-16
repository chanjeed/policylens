"""Analyze one document version and prepare a recommendation for a human reviewer."""

from collections.abc import Callable

from app.libs.ai.model_client import Audit, OllamaClient
from app.libs.ocr import SourcePage, read_pdf
from app.services.analysis import pipeline
from app.services.analysis.assessment import Findings
from app.workflows._compat import worker_entrypoint
from app.services.policies.search import Policy


def analyze_case(
    *,
    case: dict,
    documents: list[dict],
    audit: Audit | None = None,
    search_mode: str = "bm25",
    model: OllamaClient | None = None,
    reader: Callable[..., list[SourcePage]] = read_pdf,
    policies: tuple[Policy, ...] | None = None,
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
    evidence = pipeline.retrieve_evidence(review, policy, passages, model, audit, search_mode)
    pipeline.record_retrieval(result, policy, evidence)

    if not any(evidence):
        findings = Findings(findings=[])
    else:
        findings = pipeline.assess_evidence(
            review, policy, evidence, model, audit,
            documents=documents, reader=reader,
        )

    return pipeline.finalize_analysis(
        review, policy, findings, evidence, model.total_calls, decision_trace,
    )


_DEFAULT_ANALYZER = analyze_case


def worker_analyzer() -> Callable[..., dict]:
    return worker_entrypoint(analyze_case, _DEFAULT_ANALYZER, pipeline)
