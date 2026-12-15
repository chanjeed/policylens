"""Aggregate alternative paths and determine which cases need manual review."""

from collections import Counter

from app.services.policies.search import Passage, Policy
from .assessment import Findings, criterion_paths
from .clinical_rules import check_evidence as _check_evidence  # Re-exported by the worker pipeline.
from .evidence import PathOutcome, validate_path

MIN_FIELD_CONFIDENCE = 0.82
MIN_EXPEDITED_CONFIDENCE = 0.85


def field_threshold(field: str, value: object) -> float:
    """Require review whenever an expedited reading cannot set a confirmed deadline."""
    if field == "urgency" and value in ("urgent", "expedited"):
        return MIN_EXPEDITED_CONFIDENCE
    return MIN_FIELD_CONFIDENCE


def _select_outcome(outcomes: list[PathOutcome]) -> PathOutcome:
    """Any met path suffices. A negative requires evidence against every path."""
    priority = {"met": 2, "unclear": 1, "not_met": 0}
    return max(
        outcomes,
        key=lambda item: (priority[item.status], item.reason == "unchanged", bool(item.citation)),
    )


def validate_criteria(
    policy: Policy, findings: Findings, evidence: list[list[Passage]],
    decision_trace: list[dict] | None = None, corroboration: set[str] | None = None,
) -> list[dict]:
    """Validate each path independently and retain one outcome per criterion."""
    counts = Counter(finding.criterion_id for finding in findings.findings)
    resolved = {finding.criterion_id: finding for finding in findings.findings
                if counts[finding.criterion_id] == 1}
    criteria = []
    for criterion, passages in zip(policy.criteria, evidence, strict=True):
        outcomes = []
        for path_id, path_text in criterion_paths(criterion):
            finding = resolved.get(path_id)
            outcome = validate_path(
                policy, criterion, path_text, passages, finding, duplicate=counts[path_id] > 1,
            )
            outcomes.append(outcome)
            if decision_trace is not None:
                decision_trace.append({
                    "criterion_id": criterion.id, "path_id": path_id,
                    "model_result": finding.result if finding else None,
                    "validated_result": outcome.status, "reason": outcome.reason,
                })
        result, citation, reason = _select_outcome(outcomes)
        if result == "met" and reason != "unchanged" and corroboration is not None:
            corroboration.add(criterion.id)
        criteria.append({
            "criterion_id": criterion.id,
            "criterion_text": criterion.text,
            "policy_page": criterion.page,
            "supporting_policy_pages": list(criterion.supporting_pages),
            "result": result,
            "citation": citation,
            "required_documents": list(criterion.required_documents),
        })
    return criteria


def initial_review(
    case: dict, extracted: dict, pages: list[dict], review_flags: list[str], policy: Policy | None,
) -> dict:
    """Start with manual review and collect document, field and policy gaps."""
    flags = set(review_flags)
    missing = set(case.get("missing_fields") or ())
    # This gap depends only on the current match, never an earlier analysis.
    missing.discard("applicable_policy")
    for field, data in extracted.items():
        if isinstance(data, dict):
            threshold = field_threshold(field, data.get("value"))
            if data.get("value") is not None and float(data.get("confidence") or 0) >= threshold:
                missing.discard(field)
            elif data.get("value") is not None:
                flags.add("low_confidence_" + field)
        elif data not in (None, "", []):
            missing.discard(field)
    if not pages:
        missing.add("attachments")
    else:
        missing.discard("attachments")

    result = {
        "recommendation": "manual_review",
        "criteria": [],
        "policy": None,
        "extracted": extracted,
        "missing_fields": sorted(missing),
        "review_flags": sorted(flags),
        "pages": [
            {"document_id": page["document_id"], "page": page["page"], "text": page["text"][:3_000]}
            for page in pages[:64]
        ],
        "model_calls": 0,
    }
    if policy is None:
        result["missing_fields"] = sorted(missing | {"applicable_policy"})
        return result
    result["policy"] = {
        "id": policy.id, "version": policy.version, "plan_id": policy.plan_id,
        "path": policy.path, "title": policy.title, "source": policy.source,
    }
    if policy.source != "synthetic":
        # The demo covers selected indications only. A clinician must check the complete source.
        result["review_flags"].append("public_policy_review_required")
    return result


def _ready_for_corroboration_check(result: dict) -> bool:
    """Require a complete review without outstanding flags or missing fields."""
    return (
        bool(result["criteria"]) and not result["review_flags"] and not result["missing_fields"]
        and all(item["result"] == "met" for item in result["criteria"])
    )


def finalize_review(
    result: dict, policy: Policy, findings: Findings, evidence: list[list[Passage]],
    decision_trace: list[dict] | None = None,
) -> dict:
    """Recommend approval only when no criterion needs further corroboration."""
    corroboration = set()
    result["criteria"] = validate_criteria(policy, findings, evidence, decision_trace, corroboration)
    if _ready_for_corroboration_check(result):
        if corroboration:
            result["review_flags"].append("clinical_corroboration_required")
        else:
            result["recommendation"] = "approve"
    missing = set(result["missing_fields"])
    for item in result["criteria"]:
        if item["result"] != "met" and item["criterion_text"].casefold().startswith("the submitted packet"):
            missing.update(item["required_documents"])
    result["missing_fields"] = sorted(missing)
    return result


# Existing evaluation scripts and citation checks import these names.
_initial_review = initial_review
_finalize_review = finalize_review
_validate = validate_criteria
