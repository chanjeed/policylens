"""Single-process, paid release check restricted to the bundled synthetic core."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import sys

from app.libs.ai import openai_client
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.workflows.case_analysis import analyze_case
from evals.run_quality import DATASET, measure_run, passes_gate

PIN = "3e1b4047531220434bdb2f25697397fe0202306e95f1fe9e9f881a8265008752"
# Same Core fixtures plus the reviewed root-level Training-MRI.pdf demo asset.
PIN_WITH_TRAINING_MRI = "822bc48cab8b6d06439f30851d1b1a831a331dd2e19a9634b6dd7b560979ca2c"
CHAT = "gpt-6-luna"
EMBED = "medcpt"
BASE = "https://api.openai.com/v1"
# Leave room for the prior Core run's conservative USD 0.3358172 reservation.
LIMIT = 4_600_000_000  # nano USD


def verify(root):
    digest = sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise SystemExit("Unexpected fixture link")
        if path.suffix in (".json", ".pdf"):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    if digest.hexdigest() not in (PIN, PIN_WITH_TRAINING_MRI):
        raise SystemExit("Unverified release fixtures")


@dataclass
class Budget:
    reserved: int = 0
    retrieved: int = 0

    def reserve(self, amount):
        # Charge reservations before dispatch, even for failed or timed-out calls.
        if amount <= 0 or self.reserved + amount > LIMIT:
            raise SystemExit("OpenAI release spending limit reached")
        self.reserved += amount


class ReleaseClient(OllamaClient):
    """Reuse input masking and vector validation. Retrieval and reranking run locally."""

    def __init__(self, key, budget, audit):
        super().__init__(audit=audit)
        self.key = key
        self.budget = budget
        self.embed_model = EMBED

    def _post(self, route, body, *, timeout, audit):
        raise SystemExit("Local generation and Ollama embeddings prohibited")

    def generate(self, schema, *, instructions, payload, case_assessment=False, identifiers=(),
                 reference_date=None, recognized_titles=(), audit=None, num_predict=1100, timeout=60):
        if not case_assessment:
            raise SystemExit("Expected case assessment")
        masked = self._prepare_payload(payload, tuple(identifiers), reference_date,
                                       recognized_titles=recognized_titles)
        content = json.dumps(masked, ensure_ascii=False)
        if len(content) > 72_000:
            raise SystemExit("Excessive clinical evidence")
        # Standard rates in nano USD per token. Include schema and framing margin.
        wire = json.dumps([instructions, content, openai_client._output_format(schema, {})])
        self.budget.reserve(100 * (len(wire.encode()) + 4096) + 500 * num_predict)
        self.total_calls += 1
        try:
            return openai_client.generate(
                schema, model=CHAT, api_key=self.key, instructions=instructions,
                content=content, timeout=min(timeout, 60), num_predict=num_predict,
                audit=audit or self.audit,
            )
        except AnalysisUnavailable:
            raise SystemExit("OpenAI generation failed") from None


def main():
    verify(DATASET)
    labels = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())
    key = sys.stdin.read().strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key or len(labels) != 200:
        raise SystemExit("Missing credential or invalid cohort")
    os.environ.update(
        POLICYLENS_DATASET_ROOT=str(DATASET.parent),
        POLICYLENS_GENERATION_PROVIDER="openai", POLICYLENS_OPENAI_BASE_URL=BASE,
        POLICYLENS_OPENAI_MODEL=CHAT, POLICYLENS_EMBED_MODEL=EMBED,
        POLICYLENS_OPENAI_INPUT_USD_PER_MILLION="0.10",
        POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION="0.01",
        POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION="0.50",
        POLICYLENS_EMBED_BACKEND=EMBED, POLICYLENS_RERANKER=EMBED,
    )
    budget = Budget()

    def analyze(*, audit, **kwargs):
        stages = set()

        def record(event):
            if event["status"] == "complete":
                stages.add(event["stage"])
            audit(event)

        result = analyze_case(model=ReleaseClient(key, budget, record), audit=record, **kwargs)
        if {"embedding", "reranking", "generation"} <= stages:
            budget.retrieved += 1
        return result

    report = measure_run(labels, DATASET, "bm25", analyze, unavailable=(AnalysisUnavailable,))
    generation = report["generation"]
    print(json.dumps({"label_source": "bundled synthetic labels without clinical sign-off",
                      "runs": [report], "reserved_nano_usd": budget.reserved,
                      "embedding_model": EMBED, "reranker": EMBED, "reranked_cases": budget.retrieved}, indent=2))
    return int(not (passes_gate(report) and budget.retrieved == 200 and not generation["fallback_cases"]
                    and not generation["local_only_cases"] and len(generation["models"]) == 1
                    and generation["models"][0]["provider"] == "openai"
                    and generation["models"][0]["completed"] == 200))


if __name__ == "__main__":
    raise SystemExit(main())
