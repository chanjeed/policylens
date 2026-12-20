"""Offline Copilot benchmark. Run only in an isolated process with local models."""
import json
import os
from datetime import UTC, datetime
from time import perf_counter
from types import SimpleNamespace

from app.agents.copilot import agent
from app.libs.ai.model_client import OllamaClient
from evals.retrieval_cases import cases


def retrieve(item, policies, model, backend, reranker):
    os.environ["POLICYLENS_EMBED_BACKEND"] = backend
    os.environ["POLICYLENS_RERANKER"] = reranker
    case = SimpleNamespace(member_id=None, provider_id="synthetic", extracted={},
                           received_at=datetime(2026, 12, 18, tzinfo=UTC))
    groups = {
        "clinical": agent.build_passages([
            {"document_id": "test", "page": i, "text": text}
            for i, text in enumerate(item["passages"], 1)
        ]),
        "policy": policies[item["id"][:7]],
    }
    start = perf_counter()
    sources = agent.rank_sources(case, model, item["query"], groups)
    elapsed = round((perf_counter() - start) * 1000, 2)
    return dict(id=item["id"], backend=backend, reranker=reranker, ms=elapsed,
                pages=[p.page - 1 for kind, p in sources.values() if kind == "clinical"],
                candidates=[(kind, p.page, p.text) for kind, p in sources.values()])


def main():
    items = cases()
    policies = {p.id: agent.load_rules(p, None) for p in agent.load_policies()
                if p.id in {q["id"][:7] for q in items}}
    model = OllamaClient()
    if model.embed_model != "all-minilm":
        raise ValueError("Use Ollama all-minilm for the baseline")
    configs = [("ollama", "off"), ("medcpt", "medcpt"), ("medcpt", "off")]
    for cfg in configs:
        retrieve(items[0], policies, model, *cfg)
    for i, item in enumerate(items):
        offset = i % len(configs)
        for cfg in configs[offset:] + configs[:offset]:
            print(json.dumps(retrieve(item, policies, model, *cfg)), flush=True)


if __name__ == "__main__":
    main()
