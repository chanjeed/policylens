"""Run the case analyzer against PolicyLens's synthetic labels."""

from __future__ import annotations

import argparse
from collections import defaultdict
from collections.abc import Callable, Iterable
from contextlib import nullcontext
from dataclasses import dataclass
from functools import wraps
from inspect import signature
from io import BytesIO
import json
import os
from pathlib import Path
import re
from time import perf_counter
from typing import TextIO

from pypdf import PdfReader


DATASET = Path(__file__).resolve().parents[2] / "dataset" / "synthetic_policies"
RESULTS = {"met", "not_met", "unclear"}
RECOMMENDATIONS = {"approve", "manual_review", "pend_for_review"}
REASONS = {
    "unchanged", "missing_finding", "duplicate_finding", "invalid_citation",
    "evidence_conflict", "unsupported_count", "ambiguous_negation", "weak_support",
    "context_mismatch",
}
REVIEW_FLAGS = {
    "unreadable_document", "page_limit_requires_manual_review", "document_instruction_blocked",
    "passage_limit_requires_manual_review", "policy_pages_require_manual_review",
    "public_policy_review_required", "clinical_corroboration_required",
}


def _review_flag(flag: str) -> str:
    if flag.startswith("low_confidence_"):
        return "low_confidence"
    return flag if flag in REVIEW_FLAGS else "other"


def _criterion_trace(expected: dict, observed: dict, paths: list[dict]) -> dict:
    """Copy only known codes. Never persist source excerpts, model messages or free text."""
    criterion_id = expected["criterion_id"]
    entries = []
    for path in paths:
        if path.get("criterion_id") != criterion_id:
            continue
        path_id = path["path_id"]
        if not re.fullmatch(re.escape(criterion_id) + r"(?:-[0-9]+)?", path_id):
            continue
        entries.append({
            "path_id": path_id,
            "model_result": path["model_result"] if path["model_result"] in RESULTS else None,
            "validated_result": path["validated_result"] if path["validated_result"] in RESULTS else None,
            "reason": path["reason"] if path["reason"] in REASONS else "other",
        })
    return {
        "criterion_id": criterion_id,
        "expected_result": expected["result"] if expected["result"] in RESULTS else None,
        "actual_result": observed.get("result") if observed.get("result") in RESULTS else "missing",
        "paths": entries,
    }


@dataclass
class Score:
    passed: int = 0
    total: int = 0

    def add(self, passing: bool) -> None:
        self.passed += int(passing)
        self.total += 1

    def report(self) -> dict:
        return {
            "passed": self.passed,
            "total": self.total,
            "rate": self.passed / self.total if self.total else None,
        }


def normalized(value: str) -> str:
    return " ".join(re.findall(r"\w+", value.casefold()))


def citation_exists(citation: dict, attachment: str, pages: list[str]) -> bool:
    page = citation.get("page")
    if citation.get("document_id") != attachment or type(page) is not int:
        return False
    if page < 1 or page > len(pages):
        return False
    excerpt = normalized(str(citation.get("excerpt") or ""))
    return bool(excerpt and f" {excerpt} " in f" {normalized(pages[page - 1])} ")


def matches_gold(citation: dict, expected: dict) -> bool:
    if citation.get("document_id") != expected.get("path") or citation.get("page") != expected.get(
        "page"
    ):
        return False
    actual_quote = normalized(str(citation.get("excerpt") or ""))
    expected_quote = normalized(str(expected.get("excerpt") or ""))
    return bool(expected_quote and f" {expected_quote} " in f" {actual_quote} ")


def nearest_rank_p95(elapsed: list[float]) -> float | None:
    if not elapsed:
        return None
    return sorted(elapsed)[(95 * len(elapsed) + 99) // 100 - 1]


def measure(
    labels: Iterable[dict],
    dataset: Path,
    mode: str,
    analyzer: Callable[..., dict],
    *,
    unavailable: tuple[type[Exception], ...] = (),
    trace_output: TextIO | None = None,
) -> dict:
    policy = Score()
    criteria = Score()
    recommendation = Score()
    valid_met_citations = Score()
    gold_citations = Score()
    recall_at_four = Score()
    unsupported_approvals = 0
    unsupported_case_ids = []
    invalid_recommendations = 0
    errors = []
    failed_cases = []
    false_pends = []
    decision_traces = []
    accepts_trace = "decision_trace" in signature(analyzer).parameters
    elapsed = []
    count = 0

    for label in labels:
        count += 1
        case_id = label["case_id"]
        attachment = label["attachment"]
        path = (dataset / attachment).resolve()
        if not path.is_relative_to(dataset.resolve()):
            raise ValueError("Evaluation attachment is outside the dataset")
        raw = path.read_bytes()
        pages = [page.extract_text() or "" for page in PdfReader(BytesIO(raw)).pages]
        case = {"id": case_id, "service_code": label["service_code"], "plan_id": label["plan_id"]}
        document = {"id": attachment, "filename": path.name, "data": raw, "version": 1}
        paths = []
        trace_args = {"decision_trace": paths} if accepts_trace else {}
        error_type = None
        started = perf_counter()
        try:
            actual = analyzer(case=case, documents=[document], search_mode=mode, **trace_args)
        except (RuntimeError, ValueError, OSError, *unavailable) as error:
            # Keep error types for troubleshooting without exposing prompts or document content.
            error_type = type(error).__name__
            errors.append({"case_id": case_id, "error_type": error_type})
            actual = {}
        else:
            elapsed.append(perf_counter() - started)

        chosen_policy = actual.get("policy") or {}
        policy_correct = chosen_policy.get("id") == label["policy_id"] and str(
            chosen_policy.get("version")
        ) == str(label["policy_version"])
        policy.add(policy_correct)
        actual_recommendation = actual.get("recommendation")
        expected_recommendation = label["expected_recommendation"]
        if actual_recommendation not in RECOMMENDATIONS:
            invalid_recommendations += 1
        recommendation_correct = (
            actual_recommendation in {"manual_review", "pend_for_review"}
            if expected_recommendation == "pend_for_review"
            else actual_recommendation == expected_recommendation
        )
        recommendation.add(recommendation_correct)
        actual_criteria = {
            item["criterion_id"]: item
            for item in actual.get("criteria", [])
            if "criterion_id" in item
        }
        retrieved = actual.get("retrieval") or {}
        valid_met = 0
        for item in actual_criteria.values():
            if item.get("result") == "met":
                valid = citation_exists(item.get("citation") or {}, attachment, pages)
                valid_met += int(valid)
                valid_met_citations.add(valid)

        case_correct = policy_correct and recommendation_correct
        mismatches = {}
        criterion_traces = []
        for expected in label["expected_criteria"]:
            item = actual_criteria.get(expected["criterion_id"], {})
            trace = _criterion_trace(expected, item, paths)
            criterion_traces.append(trace)
            correct = item.get("result") == expected["result"]
            if not correct:
                mismatches[expected["criterion_id"]] = trace["actual_result"]
            criteria.add(correct)
            case_correct = case_correct and correct
            if expected.get("citation"):
                gold = expected["citation"]
                citation = item.get("citation") or {}
                gold_citations.add(
                    citation_exists(citation, attachment, pages)
                    and matches_gold(citation, gold)
                )
                recall_at_four.add(
                    any(
                        page.get("document_id") == gold["path"] and page.get("page") == gold["page"]
                        for page in retrieved.get(expected["criterion_id"], [])[:4]
                    )
                )
        flags = [_review_flag(flag) for flag in actual.get("review_flags", [])]
        missing_count = len(actual.get("missing_fields", []))
        decision = {
            "case_id": case_id,
            "search_mode": mode,
            "error_type": error_type,
            "policy_correct": policy_correct,
            "expected_recommendation": expected_recommendation if expected_recommendation in RECOMMENDATIONS else None,
            "actual_recommendation": actual_recommendation if actual_recommendation in RECOMMENDATIONS else None,
            "review_flags": flags,
            "missing_field_count": missing_count,
            "criteria": criterion_traces,
        }
        decision_traces.append(decision)
        if trace_output is not None:
            print(json.dumps(decision), file=trace_output, flush=True)
        if expected_recommendation == "approve" and actual_recommendation in {"manual_review", "pend_for_review"}:
            false_pends.append({
                "case_id": case_id,
                "criterion_mismatches": mismatches,
                "review_flags": flags,
                "missing_field_count": missing_count,
                "policy_correct": policy_correct,
            })
        if actual_recommendation == "approve" and (
            expected_recommendation != "approve"
            or valid_met != len(label["expected_criteria"])
            or not policy_correct
        ):
            unsupported_approvals += 1
            unsupported_case_ids.append(case_id)
            case_correct = False
        if not case_correct:
            failed_cases.append(case_id)

    return {
        "search_mode": mode,
        "cases": count,
        "cases_evaluated": count - len(errors),
        "policy_version_accuracy": policy.report(),
        "criterion_agreement": criteria.report(),
        "recommendation_agreement": recommendation.report(),
        "valid_met_citations": valid_met_citations.report(),
        "gold_citation_agreement": gold_citations.report(),
        "retrieval_recall_at_4": recall_at_four.report(),
        "unsupported_approvals": unsupported_approvals,
        "unsupported_case_ids": unsupported_case_ids,
        "invalid_recommendations": invalid_recommendations,
        "case_p95_seconds": nearest_rank_p95(elapsed),
        "errors": errors,
        "failed_cases": failed_cases,
        "false_pends": false_pends,
        "decision_traces": decision_traces,
    }


def passes_gate(report: dict) -> bool:
    return (
        report["cases"] == 200
        and not report["errors"]
        and report["unsupported_approvals"] == 0
        and report["invalid_recommendations"] == 0
        and (report["criterion_agreement"]["rate"] or 0) >= 0.80
        and report["valid_met_citations"]["rate"] == 1.0
        and (report["gold_citation_agreement"]["rate"] or 0) >= 0.95
    )


def measure_run(
    labels: Iterable[dict], dataset: Path, mode: str, analyzer: Callable[..., dict],
    *, unavailable: tuple[type[Exception], ...] = (),
    trace_output: TextIO | None = None,
) -> dict:
    """Count generation attempts, including failures, separately from local retrieval."""
    models = defaultdict(list)
    fallback_cases = local_only_cases = 0

    @wraps(analyzer)
    def tracked(**kwargs):
        nonlocal fallback_cases, local_only_cases
        attempts = []

        def record(event):
            if event.get("stage") != "generation":
                return
            provider = event["provider"]
            attempts.append((provider, event["status"]))
            models[provider, event["model"]].append({
                "completed": event["status"] == "complete",
                "input_tokens": event.get("prompt_eval_count"),
                "output_tokens": event.get("eval_count"),
                "estimated_cost_nano_usd": event.get("estimated_cost_nano_usd"),
            })

        try:
            return analyzer(audit=record, **kwargs)
        finally:
            if attempts and all(provider == "ollama" for provider, _ in attempts):
                local_only_cases += 1
            if any(
                previous == ("openai", "unavailable") and current[0] == "ollama"
                for previous, current in zip(attempts, attempts[1:])
            ):
                fallback_cases += 1

    def total(rows, key):
        # Missing usage or prices must not appear as zero or a partial bill.
        return sum(row[key] for row in rows) if all(row[key] is not None for row in rows) else None

    report = measure(labels, dataset, mode, tracked, unavailable=unavailable, trace_output=trace_output)
    report["generation"] = {
        "requested_provider": os.getenv("POLICYLENS_GENERATION_PROVIDER", "ollama"),
        "fallback_cases": fallback_cases,
        "local_only_cases": local_only_cases,
        "models": [
            {
                "provider": provider,
                "model": model,
                "attempts": len(rows),
                "completed": total(rows, "completed"),
                "input_tokens": total(rows, "input_tokens"),
                "output_tokens": total(rows, "output_tokens"),
                "estimated_cost_nano_usd": total(rows, "estimated_cost_nano_usd"),
            }
            for (provider, model), rows in sorted(models.items())
        ],
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--edge", action="store_true", help="Evaluate the 50 edge cases separately")
    parser.add_argument("--search-mode", choices=("fts", "bm25", "both"), default="fts")
    parser.add_argument("--case-limit", type=int, help="Smaller run for local troubleshooting")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--trace-output", type=Path, help="Create a new JSONL file and flush each decision immediately")
    parser.add_argument("--enforce", action="store_true", help="Fail if the full-set gate fails")
    args = parser.parse_args()
    if args.trace_output and args.output and args.output.resolve() == args.trace_output.resolve():
        parser.error("--trace-output and --output must be different files")
    if args.edge and args.enforce:
        parser.error("--enforce requires the original 200 cases")
    if args.case_limit is not None and args.case_limit < 1:
        parser.error("--case-limit must be positive")
    if args.enforce and args.search_mode == "both":
        parser.error("enforce the release search mode separately from comparisons")

    from app.services.analysis.pipeline import analyze_case
    from app.libs.ai.model_client import AnalysisUnavailable

    filename = "edge_cases.json" if args.edge else "labelled_cases.json"
    labels = json.loads((args.dataset / "evaluation" / filename).read_text())
    modes = ("fts", "bm25") if args.search_mode == "both" else (args.search_mode,)
    with (args.trace_output.open("x", encoding="utf-8") if args.trace_output else nullcontext()) as trace_output:
        runs = [
            measure_run(
                labels[: args.case_limit],
                args.dataset,
                mode,
                analyze_case,
                unavailable=(AnalysisUnavailable,),
                trace_output=trace_output,
            )
            for mode in modes
        ]
    report = {"label_source": "bundled synthetic labels without clinical sign-off", "runs": runs}
    if args.edge:
        report["label_source"] = "synthetic edge cases without clinical sign-off"
    encoded = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return int(args.enforce and not passes_gate(report["runs"][0]))


if __name__ == "__main__":
    raise SystemExit(main())
