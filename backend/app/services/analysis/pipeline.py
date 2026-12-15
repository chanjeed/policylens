"""Worker entry point for document extraction and evidence-grounded review."""

from collections.abc import Callable

from app.libs.ai.model_client import Audit, OllamaClient, openai_demo_enabled
from app.libs.ai.provenance import trusted_case
from app.libs.ocr import SourcePage, read_pdf
from app.services.policies.match import DEFAULT_PLAN, select_policy, service_code_for_match
from app.services.policies.search import Passage, Policy, demo_titles, effective_policies, load_policies
from app.privacy import known_identifiers
from app.observability.telemetry import span
from app.services.analysis.assessment import (
    INSTRUCTIONS, PATH_INSTRUCTIONS,
    Finding, Findings, Selection, Selections, _resolve, _sources, assess_criteria,
)
from app.services.analysis.intake import (
    MAX_ANALYZED_PAGES, META_TEXT, _extract_fields, _read_documents, _scrub_pages, extract_intake_fields,
)
from app.services.analysis.passages import (
    MAX_PASSAGES, PASSAGE_LENGTH,
    _load_rules, _passages, _policy_passages, policy_passages,
)
from app.services.analysis.retrieval import retrieve
from app.services.analysis.clinical_summary import clinical_summary, selected_excerpts
from app.services.analysis.review import (
    MIN_FIELD_CONFIDENCE, _check_evidence, _finalize_review, _initial_review, _validate,
)

# Keep existing imports for the worker, policy tools, evaluations and citation checks.
__all__ = [
    "analyze_case", "extract_intake_fields", "policy_passages",
    "INSTRUCTIONS", "PATH_INSTRUCTIONS", "MAX_ANALYZED_PAGES", "MAX_PASSAGES",
    "META_TEXT", "MIN_FIELD_CONFIDENCE", "PASSAGE_LENGTH",
    "Finding", "Findings", "Selection", "Selections",
    "_check_evidence", "_load_rules", "_passages", "_policy_passages", "_resolve", "_sources", "_validate",
]


def analyze_case(
    *,
    case: dict,
    documents: list[dict],
    audit: Audit | None = None,
    search_mode: str = "fts",
    model: OllamaClient | None = None,
    reader: Callable[..., list[SourcePage]] = read_pdf,
    policies: tuple[Policy, ...] | None = None,
    read_policy_pages: Callable[[str], list[str]] | None = None,
    read_policy_index: Callable[..., list[list[Passage]] | None] | None = None,
    decision_trace: list[dict] | None = None,
) -> dict:
    """Extract locally, rank sanitized evidence, then validate every model citation."""
    with span("case.documents", document_count=len(documents)):
        source, review_flags = _read_documents(documents, reader)
    extracted = dict(case.get("extracted") or {})
    plan_id = case.get("plan_id") or DEFAULT_PLAN
    catalog = load_policies() if policies is None else policies
    effective = tuple(effective_policies(catalog, plan_id, case.get("received_at")))
    _extract_fields(source, extracted, case=case, policies=effective)

    titles = demo_titles()
    identifiers = known_identifiers(case, extracted, str(case.get("id") or ""),
                                    tuple(str(document["id"]) for document in documents))
    reference = case.get("received_at")
    pages = _scrub_pages(source, identifiers, reference, titles)

    policy, _ = select_policy(
        effective, service_code=service_code_for_match(case.get("service_code"), extracted),
        service_type=case.get("service_type"), policy_id=case.get("policy_id"),
        policy_version=case.get("policy_version"),
    )
    result = _initial_review(case, extracted, pages, review_flags, policy)
    if policy is None:
        # Retain optional selection constraints absent from the Case table.
        for key in ("service_type", "policy_version"):
            if case.get(key):
                result[key] = case[key]
        return result

    passages = _passages(pages)
    if len(passages) > MAX_PASSAGES:
        result["review_flags"].append("passage_limit_requires_manual_review")
        passages = passages[:MAX_PASSAGES]

    if not passages:
        result["criteria"] = _validate(policy, Findings(findings=[]), [[] for _ in policy.criteria], decision_trace)
        return result

    model = model or OllamaClient(audit=audit)
    with span("rag.retrieve", passage_count=len(passages), criterion_count=len(policy.criteria)) as retrieval_span:
        retrieval = retrieve(
            policy, passages, model=model, identifiers=identifiers, reference=reference, titles=titles,
            audit=audit, search_mode=search_mode, read_policy_pages=read_policy_pages,
            read_policy_index=read_policy_index,
        )
        retrieval_span.set(status=retrieval.policy_search or "no_evidence",
                           hit_count=sum(map(len, retrieval.evidence)))
    evidence = retrieval.evidence
    result["retrieval"] = {
        criterion.id: [
            {"document_id": passage.document_id, "page": passage.page} for passage in ranked
        ]
        for criterion, ranked in zip(policy.criteria, evidence, strict=True)
    }
    if retrieval.policy_search is not None:
        result["policy_search"] = retrieval.policy_search
        if retrieval.ranked_rules is None:
            result["review_flags"].append("policy_pages_require_manual_review")
            result["criteria"] = _validate(policy, Findings(findings=[]), [[] for _ in policy.criteria], decision_trace)
            return result
        with span("case.assess"):
            findings = assess_criteria(
                policy, pages, evidence, retrieval.ranked_rules, model=model,
                verified_case=(
                    openai_demo_enabled() and reader is read_pdf
                    and trusted_case(documents, policy, retrieval.ranked_rules)
                ),
                identifiers=identifiers, reference=reference, titles=titles, audit=audit,
            )
    else:
        findings = Findings(findings=[])
    result["model_calls"] = model.total_calls
    with span("case.validate"):
        result = _finalize_review(result, policy, findings, evidence, decision_trace)
        selected = selected_excerpts(findings.clinical_sources, pages, evidence)
        result["clinical_summary"] = clinical_summary(result, selected)
        return result
