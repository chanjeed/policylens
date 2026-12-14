"""Run the case analyzer against PolicyLens's synthetic labels."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from io import BytesIO
import json
from pathlib import Path
import re
from time import perf_counter

from pypdf import PdfReader


DATASET = Path(__file__).resolve().parents[2] / "dataset" / "synthetic_policies"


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
        started = perf_counter()
        try:
            actual = analyzer(case=case, documents=[document], search_mode=mode)
        except (RuntimeError, ValueError, OSError, *unavailable) as error:
            # Keep error types for troubleshooting without exposing prompts or document content.
            errors.append({"case_id": case_id, "error_type": type(error).__name__})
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
        if actual_recommendation not in {"approve", "manual_review", "pend_for_review"}:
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
        for expected in label["expected_criteria"]:
            item = actual_criteria.get(expected["criterion_id"], {})
            correct = item.get("result") == expected["result"]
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--search-mode", choices=("fts", "bm25", "both"), default="fts")
    parser.add_argument("--case-limit", type=int, help="Smaller run for local troubleshooting")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--enforce", action="store_true", help="Fail if the full-set gate fails")
    args = parser.parse_args()
    if args.case_limit is not None and args.case_limit < 1:
        parser.error("--case-limit must be positive")
    if args.enforce and args.search_mode == "both":
        parser.error("enforce the release search mode separately from comparisons")

    from app.services.analysis.pipeline import analyze_case
    from app.libs.ai.model_client import AnalysisUnavailable

    labels = json.loads((args.dataset / "evaluation" / "labelled_cases.json").read_text())
    modes = ("fts", "bm25") if args.search_mode == "both" else (args.search_mode,)
    report = {
        "label_source": "bundled synthetic labels without clinical sign-off",
        "runs": [
            measure(
                labels[: args.case_limit],
                args.dataset,
                mode,
                analyze_case,
                unavailable=(AnalysisUnavailable,),
            )
            for mode in modes
        ],
    }
    encoded = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)
    return int(args.enforce and not passes_gate(report["runs"][0]))


if __name__ == "__main__":
    raise SystemExit(main())
