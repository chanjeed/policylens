import json

from evals.run_quality import DATASET, measure_run


LABELS = json.loads((DATASET / "evaluation" / "labelled_cases.json").read_text())[:2]
REMOTE = {
    "stage": "generation", "provider": "openai", "model": "gpt-4.1-mini",
    "status": "complete", "prompt_eval_count": 110, "eval_count": 30,
    "estimated_cost_nano_usd": 1234, "masked_prompt": "excluded text",
}


def test_comparison_reports_generation_only(monkeypatch):
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")

    def analyze(*, audit, **kwargs):
        audit({"stage": "embedding", "prompt_eval_count": 360})
        audit(REMOTE)
        return {}

    run = measure_run(LABELS, DATASET, "bm25", analyze)
    assert run["generation"] == {
        "requested_provider": "openai", "fallback_cases": 0, "local_only_cases": 0,
        "models": [{
            "provider": "openai", "model": "gpt-4.1-mini", "attempts": 2, "completed": 2,
            "input_tokens": 220, "output_tokens": 60, "estimated_cost_nano_usd": 2468,
        }],
    }


def test_local_only_and_fallback_are_distinct_even_when_analysis_fails(monkeypatch):
    monkeypatch.setenv("POLICYLENS_GENERATION_PROVIDER", "openai")

    def analyze(*, case, audit, **kwargs):
        if case["id"] == LABELS[0]["case_id"]:
            audit({"stage": "generation", "provider": "openai", "model": "gpt-4.1-mini",
                   "status": "unavailable"})
        audit({"stage": "generation", "provider": "ollama", "model": "qwen2.5:7b",
               "status": "complete", "prompt_eval_count": 50, "eval_count": 10})
        raise RuntimeError("excluded text")

    run = measure_run(LABELS, DATASET, "bm25", analyze)
    assert len(run["errors"]) == 2
    assert "excluded text" not in json.dumps(run)
    usage = run["generation"]
    assert usage["fallback_cases"] == usage["local_only_cases"] == 1
    local, remote = usage["models"]
    assert local["completed"] == 2 and local["estimated_cost_nano_usd"] is None
    assert remote["attempts"] == 1 and remote["completed"] == 0
    assert remote["input_tokens"] is None and remote["estimated_cost_nano_usd"] is None
