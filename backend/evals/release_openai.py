"""Single-process, paid release check restricted to the bundled synthetic core."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import sys

import httpx

from app.libs.ai import openai_client
from app.libs.ai.model_client import AnalysisUnavailable, OllamaClient
from app.workflows.case_analysis import analyze_case
from evals.run_quality import DATASET, measure_run, passes_gate

PIN = "3e1b4047531220434bdb2f25697397fe0202306e95f1fe9e9f881a8265008752"
CHAT = "gpt-4.1-mini"
EMBED = "text-embedding-3-small"
BASE = "https://api.openai.com/v1"
LIMIT = 5_000_000_000  # nano USD


def verify(root):
    digest = sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise SystemExit("Unexpected fixture link")
        if path.suffix in (".json", ".pdf"):
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    if digest.hexdigest() != PIN:
        raise SystemExit("Unverified release fixtures")


@dataclass
class Budget:
    reserved: int = 0
    embeddings: int = 0

    def reserve(self, amount):
        # Charge reservations before dispatch, even for failed or timed-out calls.
        if amount <= 0 or self.reserved + amount > LIMIT:
            raise SystemExit("OpenAI release spending limit reached")
        self.reserved += amount


class ReleaseClient(OllamaClient):
    """Reuse input masking and vector validation. No local model transport."""

    def __init__(self, key, budget, audit):
        super().__init__(audit=audit)
        self.key = key
        self.budget = budget
        self.embed_model = EMBED

    def _post(self, route, body, *, timeout, audit):
        if route != "/api/embed":
            raise SystemExit("Local generation prohibited")
        texts = body["input"]
        # Upper bound of one token per UTF-8 byte plus batch framing.
        self.budget.reserve(20 * (len(json.dumps(texts).encode()) + 256))
        self.total_calls += 1
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
                response = client.post(
                    BASE + "/embeddings", headers={"Authorization": "Bearer " + self.key},
                    json={"model": EMBED, "input": texts, "encoding_format": "float"},
                )
                response.raise_for_status()
                data = response.json()
            rows = data["data"]
            if data["model"] != EMBED or [row["index"] for row in rows] != list(range(len(texts))):
                raise ValueError
            vectors = [row["embedding"] for row in rows]
            if any(len(vector) != 1536 for vector in vectors):
                raise ValueError
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            raise SystemExit("OpenAI embedding failed") from None
        self.budget.embeddings += 1
        return {"embeddings": vectors}

    def generate(self, schema, *, instructions, payload, verified_case=False, identifiers=(),
                 reference_date=None, recognized_titles=(), audit=None, num_predict=1100, timeout=60):
        if not verified_case:
            raise SystemExit("Unverified clinical evidence")
        masked = self._prepare_payload(payload, tuple(identifiers), reference_date,
                                       recognized_titles=recognized_titles)
        content = json.dumps(masked, ensure_ascii=False)
        if len(content) > 72_000:
            raise SystemExit("Excessive clinical evidence")
        # Standard rates in nano USD per token. Include schema and framing margin.
        wire = json.dumps([instructions, content, openai_client._output_format(schema, {})])
        self.budget.reserve(400 * (len(wire.encode()) + 4096) + 1600 * num_predict)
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
        POLICYLENS_OPENAI_MODEL=CHAT, POLICYLENS_CHAT_MODEL=CHAT, POLICYLENS_EMBED_MODEL=EMBED,
        POLICYLENS_OPENAI_INPUT_USD_PER_MILLION="0.40",
        POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION="0.10",
        POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION="1.60",
    )
    budget = Budget()

    def analyze(*, audit, **kwargs):
        return analyze_case(model=ReleaseClient(key, budget, audit), audit=audit, **kwargs)

    report = measure_run(labels, DATASET, "fts", analyze, unavailable=(AnalysisUnavailable,))
    generation = report["generation"]
    print(json.dumps({"label_source": "bundled synthetic labels without clinical sign-off",
                      "runs": [report], "reserved_nano_usd": budget.reserved,
                      "embedding_model": EMBED, "embedding_batches": budget.embeddings}, indent=2))
    return int(not (passes_gate(report) and budget.embeddings and not generation["fallback_cases"]
                    and not generation["local_only_cases"] and len(generation["models"]) == 1
                    and generation["models"][0]["provider"] == "openai"
                    and generation["models"][0]["completed"] == 200))


if __name__ == "__main__":
    raise SystemExit(main())
