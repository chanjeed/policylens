"""Score synthetic chart QA with BM25 retrieval and an optional generator."""
import argparse
import json
import logging
import math
import os
from pathlib import Path
from statistics import mean
import subprocess
import re

from app.services.policies.search import bm25
from evals.retrieval_cases import cases

SCORER = Path("/opt/deepeval/bin/python")


class JudgeTimeout(TimeoutError):
    """The scorer timed out waiting for the provider."""


def score_batch(rows, judge):
    if not SCORER.is_file():
        return evaluate(rows, metrics(judge))
    # Only the scorer needs DeepEval's Click version. Never forward DB credentials.
    env = {key: os.environ[key] for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "HOME", "PATH")
           if key in os.environ}
    env.update(DEEPEVAL_TELEMETRY_OPT_OUT="YES", PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run(
        [str(SCORER), "-m", "evals.score_batch"], env=env,
        input=json.dumps({"rows": rows, "judge": judge}), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
    )
    response = json.loads(result.stdout)
    if "error" in response:
        error = response["error"]
        if isinstance(error, str) and re.fullmatch(r"[A-Za-z_]{1,64}(?: HTTP [1-5][0-9]{2})?", error):
            logging.getLogger(__name__).error("DeepEval scorer failed (%s)", error)
        if error == "APITimeoutError":
            phase = response.get("phase")
            elapsed = response.get("elapsed_ms")
            logging.getLogger(__name__).error(
                "Judge timeout phase=%s elapsed_ms=%s",
                phase if phase in ("ReadTimeout", "WriteTimeout", "ConnectTimeout", "PoolTimeout") else "unknown",
                elapsed if isinstance(elapsed, int) else "unknown",
            )
            raise JudgeTimeout()
        raise RuntimeError("Scoring failed")
    return response


def examples(items, limit):
    rows = []
    for item in items:
        if not item["relevant"]:
            continue
        pages = item["passages"]
        scores = bm25(item["query"], pages)
        ranked = sorted(range(len(pages)), key=scores.__getitem__, reverse=True)
        rows.append(dict(
            name=item["id"], input=item["query"],
            retrieval_context=[pages[i] for i in ranked[:4]],
            expected_output="\n".join(pages[i] for i in item["relevant"]),
        ))
        if len(rows) == limit:
            break
    return rows


def metrics(model):
    from deepeval.metrics import (
        AnswerRelevancyMetric, ContextualPrecisionMetric,
        ContextualRecallMetric, ContextualRelevancyMetric, FaithfulnessMetric,
    )
    if model == "gpt-6-luna":
        from evals.luna_judge import LunaJudge

        model = LunaJudge(model)
    return {
        name: cls(model=model, async_mode=False, include_reason=False)
        for name, cls in (
            ("faithfulness", FaithfulnessMetric),
            ("contextual_precision", ContextualPrecisionMetric),
            ("contextual_recall", ContextualRecallMetric),
            ("contextual_relevancy", ContextualRelevancyMetric),
            ("answer_relevancy", AnswerRelevancyMetric),
        )
    }


def generate(client, model, question, context):
    response = client.responses.create(
        model=model, store=False,
        instructions="Answer only from the supplied chart pages. State if evidence is insufficient.",
        input=question + "\n\n" + "\n\n".join(context),
    )
    return response.output_text.strip()


def evaluate(rows, judges, answer=None):
    from deepeval.test_case import LLMTestCase

    results = []
    for row in rows:
        row = row.copy()
        output = row.pop("actual_output") if answer is None else answer(row["input"], row["retrieval_context"])
        if not output.strip():
            raise ValueError(f"Empty answer for {row['name']}")
        case = LLMTestCase(**row, actual_output=output)
        scores = {}
        for key, metric in judges.items():
            score = metric.measure(case)
            if score is None or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError(f"Invalid {key} for {case.name}")
            scores[key] = score
        results.append(dict(id=case.name, scores=scores))
    return dict(results=results, means={
        key: mean(r["scores"][key] for r in results) for key in judges
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--review", action="store_true", help="Run synthetic Core through MedCPT and case review")
    parser.add_argument("--judge", help="Explicit DeepEval judge model")
    parser.add_argument("--generator", help="OpenAI answer model (default: first passage)")
    parser.add_argument("--live", action="store_true", help="Allow billable model calls")
    args = parser.parse_args()
    if args.limit < 1 or (args.live and not args.judge):
        parser.error("Use a positive limit and specify --judge for live scoring")
    os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"
    if args.review:
        if args.generator:
            parser.error("--review uses the release generator")
        from evals.medcpt_review import run_review

        report = run_review(args.limit, args.judge, args.live, score_batch)
        print(json.dumps(report, indent=2))
        return
    items = cases()
    rows = examples(items, args.limit)
    report = dict(retriever="bm25@4", generator=args.generator or "extractive-top1",
                  judge=args.judge, live=args.live, selected=len(rows),
                  excluded_no_reference=sum(not item["relevant"] for item in items))
    if args.live:
        def answer(question, context):
            return context[0]

        if args.generator:
            from functools import partial
            from openai import OpenAI

            answer = partial(generate, OpenAI(), args.generator)
        report.update(evaluate(rows, metrics(args.judge), answer))
    else:
        report["ids"] = [r["name"] for r in rows]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
