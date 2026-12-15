"""Validate synthetic evaluations and project only aggregate data for Operations."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from evals.run_quality import Score, complete_cohort, feedback_version, passes_gate


Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Count = Annotated[int, Field(ge=0, le=2**53 - 1)]


class _Record(BaseModel):
    # Drop even legitimate evaluation-only data (case ids beyond validation,
    # review flags, evidence traces, raw errors) at the import boundary.
    model_config = ConfigDict(strict=True, allow_inf_nan=False, hide_input_in_errors=True)


class _Metric(_Record):
    passed: Count
    total: Count
    rate: float | None

    def model_post_init(self, context):
        if self.passed > self.total or self.rate != (self.passed / self.total if self.total else None):
            raise ValueError("inconsistent metric")


class _Trace(_Record):
    case_id: str
    policy_key: Annotated[str, Field(pattern=r"^SYN-[0-9]{3}@[0-9]{1,5}$")]
    service_code: Annotated[str, Field(pattern=r"^SYN-SVC-[0-9]{3}$")]
    expected_recommendation: Literal["approve", "manual_review", "pend_for_review"]
    actual_recommendation: Literal["approve", "manual_review", "pend_for_review"] | None
    error_type: str | None


class _Model(_Record):
    provider: Literal["ollama", "openai"]
    model: Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,95}$")]
    estimated_cost_nano_usd: Count | None


class _Generation(_Record):
    fallback_cases: Count
    models: list[_Model]


class _Run(_Record):
    run_id: str
    evaluated_at: str
    dataset: Literal["core", "edge", "feedback"]
    dataset_version: Digest
    scoring_version: Annotated[str, Field(pattern=r"^[0-9]{1,5}$")]
    config_version: Digest
    pricing_version: Digest
    search_mode: Literal["fts", "bm25"]
    search_backend: Literal["postgresql", "portable"]
    trials: Annotated[int, Field(ge=1)]
    cases: Annotated[int, Field(ge=1)]
    cases_evaluated: Count
    errors: list[dict]
    generation: _Generation
    decision_traces: list[_Trace]
    recommendation_agreement: _Metric
    approval_recall: _Metric
    criterion_agreement: _Metric
    valid_met_citations: _Metric
    gold_citation_agreement: _Metric
    unsupported_approvals: Count
    unsupported_case_ids: list[str]
    invalid_recommendations: Count
    case_p95_seconds: Annotated[float, Field(ge=0)] | None


def _metrics(rows: list[_Trace], unsupported: set[str]) -> dict:
    agreement, recall = Score(), Score()
    false_pends = 0
    for row in rows:
        expected, actual = row.expected_recommendation, row.actual_recommendation
        agreement.add(actual == expected or (expected == "pend_for_review" and actual == "manual_review"))
        if expected == "approve":
            recall.add(actual == "approve")
            false_pends += int(actual in {"manual_review", "pend_for_review"})
    return {
        "cases": len(rows),
        "recommendation_agreement": agreement.report(),
        "approval_recall": recall.report(),
        "false_pends": false_pends,
        "unsupported_approvals": sum(row.case_id in unsupported for row in rows),
    }


def _slices(rows: list[_Trace], unsupported: set[str], field: str) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        groups[getattr(row, field)].append(row)
    return [{"key": key, **_metrics(group, unsupported)} for key, group in sorted(groups.items())]


def _check_feedback(run: _Run, labels: list[dict] | None) -> None:
    """Require current approvals and matching inputs again at import time."""
    if not labels or len(labels) != run.cases or feedback_version(labels) != run.dataset_version:
        raise ValueError("unapproved or stale feedback evaluation")
    if run.generation.fallback_cases or any(model.provider != "ollama" for model in run.generation.models):
        raise ValueError("feedback evaluation must run locally")
    for label, trace in zip(labels, run.decision_traces, strict=True):
        if (trace.case_id != label["case_id"]
                or trace.expected_recommendation != label["expected_recommendation"]
                or trace.policy_key != f'{label["policy_id"]}@{label["policy_version"]}'
                or trace.service_code != label["service_code"]):
            raise ValueError("feedback traces do not match approved labels")


def _summary(raw: dict, approved_labels: list[dict] | None) -> dict:
    run = _Run.model_validate(raw)
    stamp = datetime.fromisoformat(run.evaluated_at)
    if stamp.tzinfo is None:
        raise ValueError("missing evaluation timezone")
    rows = run.decision_traces
    unsupported = set(run.unsupported_case_ids)
    summary = run.model_dump(exclude={
        "errors", "unsupported_case_ids", "decision_traces", "generation",
    })
    totals = _metrics(rows, unsupported)
    if (any(summary[key] != value for key, value in totals.items() if key != "false_pends")
            or run.cases_evaluated + len(run.errors) != run.cases
            or sum(row.error_type is not None for row in rows) != len(run.errors)
            or sum(row.actual_recommendation is None for row in rows) != run.invalid_recommendations
            or run.generation.fallback_cases > run.cases):
        raise ValueError("inconsistent evaluation counts")

    costs = [model.estimated_cost_nano_usd for model in run.generation.models]
    if run.dataset == "feedback":
        _check_feedback(run, approved_labels)
        complete = True
    else:
        complete = complete_cohort(raw["decision_traces"], run.dataset)
    gate = "pass" if passes_gate(raw) else "fail"
    summary.update(
        run_id=str(UUID(run.run_id)),
        evaluated_at=stamp.astimezone(timezone.utc).isoformat(),
        complete=complete,
        gate=gate if run.dataset == "core" else "not_applicable",
        error_count=len(run.errors),
        models=[f"{item.provider}/{item.model}" for item in run.generation.models],
        fallback_cases=run.generation.fallback_cases,
        estimated_cost_nano_usd=sum(costs) if costs and None not in costs else None,
        false_pends=totals["false_pends"],
        by_policy=_slices(rows, unsupported, "policy_key"),
        by_service=_slices(rows, unsupported, "service_code"),
    )
    return summary


def summarize(report: dict, *, approved_labels: list[dict] | None = None) -> list[dict]:
    """Project a runner report. Do not echo untrusted validation inputs in CLI errors."""
    try:
        runs = report["runs"]
        if not isinstance(runs, list) or not 1 <= len(runs) <= 2:
            raise ValueError
        summaries = [_summary(run, approved_labels) for run in runs]
        if len({row["search_mode"] for row in summaries}) != len(summaries):
            raise ValueError
        return summaries
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("Invalid or unsupported synthetic evaluation report") from None


def compare_runs(baseline: dict, candidate: dict) -> dict:
    """Compare summaries, independently of the absolute release gate."""
    reasons = [name for name in ("dataset", "dataset_version", "scoring_version", "search_mode", "search_backend", "trials")
               if not baseline.get(name) or baseline.get(name) != candidate.get(name)]
    if any(not row.get("complete") for row in (baseline, candidate)):
        reasons.append("incomplete_cohort")
    if any(row.get("error_count") != 0 for row in (baseline, candidate)):
        reasons.append("runtime_errors")
    if any(not row.get("models") for row in (baseline, candidate)):
        reasons.append("missing_models")
    result = {
        "baseline_id": baseline["run_id"], "baseline_models": baseline["models"],
        "status": "incomparable", "reasons": reasons, "warnings": [], "deltas": {},
    }
    if reasons:
        return result

    for metric in ("false_pends", "approval_recall", "case_p95_seconds", "estimated_cost_nano_usd"):
        old, new = baseline[metric], candidate[metric]
        if metric == "approval_recall":
            old, new = old["rate"], new["rate"]
        if metric == "estimated_cost_nano_usd" and (
            not baseline.get("pricing_version") or baseline["pricing_version"] != candidate.get("pricing_version")
        ):
            old = None
        if old is None or new is None:
            result["deltas"][metric] = None
            continue
        result["deltas"][metric] = new - old
        if ((metric == "false_pends" and new > old)
                or (metric == "approval_recall" and new < old)
                or (metric == "case_p95_seconds" and old > 0 and new * 100 > old * 120)
                or (metric == "estimated_cost_nano_usd" and old > 0 and new * 100 > old * 115)):
            result["warnings"].append(metric)
    result["status"] = "warning" if result["warnings"] else "ok"
    return result
