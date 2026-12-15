"""Compare the two local ranking paths during synthetic intake and review."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from uuid import uuid4

import httpx

from app.services.analysis.passages import bundled_policy_passages
from app.database.session import engine
from app.libs.ai.model_client import OllamaClient
from app.services.policies.search import load_policies, rank_passages
from app.privacy import dataset_root
from evals.run_quality import nearest_rank_p95


def main():
    assert engine.dialect.name == "postgresql"
    model = OllamaClient()
    elapsed = {"fts": [], "bm25": []}
    hits = {"fts": 0, "bm25": 0}
    with httpx.Client(base_url="http://127.0.0.1:8000/api/", trust_env=False) as client, ThreadPoolExecutor(2) as pool:
        client.post("session", json={"account": "provider"}).raise_for_status()
        for index, policy in enumerate(load_policies()):
            queries = [f"{policy.title}. {c.text} {' '.join(c.required_documents)}" for c in policy.criteria]
            passages = list(bundled_policy_passages(dataset_root(), policy))
            for mode in (("fts", "bm25") if index % 2 == 0 else ("bm25", "fts")):
                payload = {"external_id": str(uuid4()), "member_id": "SYN-BENCH",
                           "service_code": policy.service_codes[0], "plan_id": policy.plan_id}
                submit = pool.submit(client.post, "intakes/json", json=payload)
                review = pool.submit(client.get, "cases")
                start = perf_counter()
                ranks = rank_passages(queries, passages, model.embed, mode=mode)
                elapsed[mode].append(perf_counter() - start)
                assert submit.result().status_code == 202 and review.result().status_code == 200
                hits[mode] += sum(c.page in [r.page for r in rows]
                                  for c, rows in zip(policy.criteria, ranks, strict=True))
    for mode, values in elapsed.items():
        print(mode, len(values), "searches, top-4 hits", hits[mode], "p95 seconds", nearest_rank_p95(values))


if __name__ == "__main__":
    main()
