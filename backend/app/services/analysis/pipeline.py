"""Individual stages for the case analysis workflow."""

from collections.abc import Callable
from typing import NamedTuple

from app.libs.ai.model_client import Audit, OllamaClient
from app.libs.ocr import SourcePage, read_pdf
from app.services.policies.match import DEFAULT_PLAN, select_policy, service_code_for_match
from app.services.policies.search import Passage, Policy, demo_titles, effective_policies, load_policies
from app.privacy import known_identifiers
from app.observability.telemetry import span
from .assessment import Findings, assess_criteria
from .clinical_summary import clinical_summary, selected_excerpts
from .intake import fax_plan, scrub_pages
from .passages import MAX_PASSAGES, build_passages
from .retrieval import retrieve
from .review import finalize_review, initial_review, validate_criteria

# scripts/check_pipeline_load.py instruments these two hooks on this module.
from .intake import extract_fields as _extract_fields, read_documents as _read_documents

# Legacy re-exports only. Import new dependencies directly from their owning modules.
from .assessment import INSTRUCTIONS, PATH_INSTRUCTIONS, Finding, Selection, Selections, _resolve, _sources
from .clinical_rules import check_evidence as _check_evidence
from .intake import MAX_ANALYZED_PAGES, META_TEXT, _scrub_pages, extract_intake_fields
from .passages import PASSAGE_LENGTH, _load_rules, _passages, _policy_passages, policy_passages
from .review import MIN_FIELD_CONFIDENCE, _finalize_review, _initial_review, _validate


def __getattr__(name):
    if name == "analyze_case":
        from app.workflows.case_analysis import analyze_case
        return analyze_case
    raise AttributeError(name)


class PreparedReview(NamedTuple):
    policy: Policy | None
    pages: list[dict]
    identifiers: tuple[str, ...]
    reference: str | None
    titles: tuple[str, ...]
    result: dict


def finalize_analysis(
    review: PreparedReview, policy: Policy, findings: Findings, evidence: list[list[Passage]],
    model_calls: int, decision_trace: list[dict] | None,
) -> dict:
    result = review.result
    result["model_calls"] = model_calls
    with span("case.validate"):
        result = finalize_review(result, policy, findings, evidence, decision_trace)
        selected = selected_excerpts(findings.clinical_sources, review.pages, evidence)
        result["clinical_summary"] = clinical_summary(result, selected)
        return result


def prepare_review(
    case: dict, documents: list[dict], reader: Callable[..., list[SourcePage]],
    policies: tuple[Policy, ...] | None,
) -> PreparedReview:
    """Extract fields locally, mask identifiers and select the applicable policy."""
    with span("case.documents", document_count=len(documents)):
        source, review_flags = _read_documents(documents, reader)
    extracted = dict(case.get("extracted") or {})
    plan_id = case.get("plan_id") or DEFAULT_PLAN
    if not case.get("plan_id") and "document_instruction_blocked" not in review_flags:
        fax_ids = {str(doc["id"]) for doc in documents if doc.get("kind", doc.get("source")) == "fax"}
        reading = fax_plan([(key, page) for key, page in source if key in fax_ids])
        if reading:
            if reading["value"]:
                extracted["plan_id"] = reading
            if reading["value"] and reading["confidence"] >= MIN_FIELD_CONFIDENCE:
                plan_id = reading["value"]
            else:
                plan_id = None
                review_flags.append("unverified_fax_plan")
    catalog = load_policies() if policies is None else policies
    effective = tuple(effective_policies(catalog, plan_id, case.get("received_at"))) if plan_id else ()
    _extract_fields(source, extracted, case=case, policies=effective)

    titles = demo_titles()
    identifiers = known_identifiers(case, extracted, str(case.get("id") or ""),
                                    tuple(str(document["id"]) for document in documents))
    reference = case.get("received_at")
    pages = scrub_pages(source, identifiers, reference, titles)

    policy, _ = select_policy(
        effective, service_code=service_code_for_match(case.get("service_code"), extracted),
        service_type=case.get("service_type"), policy_id=case.get("policy_id"),
        policy_version=case.get("policy_version"),
    )
    result = initial_review(case, extracted, pages, review_flags, policy)
    if plan_id is None:
        result["missing_fields"] = sorted(set(result["missing_fields"]) | {"plan_id"})
    if policy is None:
        # Retain optional selection constraints absent from the Case table.
        for key in ("service_type", "policy_version"):
            if case.get(key):
                result[key] = case[key]
    return PreparedReview(policy, pages, identifiers, reference, titles, result)


def review_passages(pages: list[dict], flags: list[str]) -> list[Passage]:
    passages = build_passages(pages)
    if len(passages) > MAX_PASSAGES:
        flags.append("passage_limit_requires_manual_review")
        passages = passages[:MAX_PASSAGES]
    return passages


def review_without_evidence(result: dict, policy: Policy, decision_trace: list[dict] | None) -> dict:
    empty_evidence = [[] for _ in policy.criteria]
    result["criteria"] = validate_criteria(policy, Findings(findings=[]), empty_evidence, decision_trace)
    return result


def record_retrieval(result: dict, policy: Policy, evidence: list[list[Passage]]) -> None:
    # Page previews are truncated. Retain a masked chunk once if the same
    # passage cannot be reconstructed from this analysis's stored pages.
    preview = {p.key: p for p in build_passages(result["pages"])}
    result["retrieval_excerpts"] = {
        p.key: p.text for ranked in evidence for p in ranked if preview.get(p.key) != p
    }
    result["retrieval"] = {
        criterion.id: [
            {"document_id": passage.document_id, "page": passage.page, "passage": passage.key}
            for passage in ranked
        ]
        for criterion, ranked in zip(policy.criteria, evidence, strict=True)
    }


def retrieve_evidence(
    review: PreparedReview, policy: Policy, passages: list[Passage], model: OllamaClient,
    audit: Audit | None, search_mode: str,
) -> list[list[Passage]]:
    with span("rag.retrieve", passage_count=len(passages), criterion_count=len(policy.criteria)) as retrieval_span:
        evidence = retrieve(
            policy, passages, model=model, identifiers=review.identifiers,
            reference=review.reference, titles=review.titles,
            audit=audit, search_mode=search_mode,
        )
        retrieval_span.set(status="hit" if any(evidence) else "no_evidence",
                           hit_count=sum(map(len, evidence)))
    return evidence


def assess_evidence(
    review: PreparedReview, policy: Policy, evidence: list[list[Passage]],
    model: OllamaClient, audit: Audit | None, reader: Callable[..., list[SourcePage]],
) -> Findings:
    with span("case.assess"):
        previous_fallbacks = getattr(model, "local_fallbacks", 0)
        findings = assess_criteria(
            policy, review.pages, evidence, model=model,
            case_assessment=reader is read_pdf,
            identifiers=review.identifiers, reference=review.reference,
            titles=review.titles, audit=audit,
        )
        if getattr(model, "local_fallbacks", 0) != previous_fallbacks:
            # Keep validated citations, but require clinical review of alternate-model results.
            review.result["review_flags"].append("local_model_fallback")
        return findings


__all__ = [
    "analyze_case", "extract_intake_fields", "policy_passages",
    "INSTRUCTIONS", "PATH_INSTRUCTIONS", "MAX_ANALYZED_PAGES", "MAX_PASSAGES",
    "META_TEXT", "MIN_FIELD_CONFIDENCE", "PASSAGE_LENGTH",
    "Finding", "Findings", "Selection", "Selections",
    "_check_evidence", "_load_rules", "_passages", "_policy_passages", "_resolve", "_sources", "_validate",
]
