"""M10: run inside the migrated Compose API with the real embedding model."""
from datetime import timedelta

from app.services.analysis.passages import bundled_policy_passages
from app.database.session import engine
from app.libs.ai.model_client import OllamaClient
from app.services.policies.search import load_policies, policy_candidates, rank_passages
from app.privacy import dataset_root


def main():
    if engine.dialect.name != "postgresql":
        raise RuntimeError("PostgreSQL is required")
    model = OllamaClient()
    policies = load_policies()
    assert len({p.id for p in policies}) >= 10
    hits = total = 0
    for policy in policies:
        request = dict(plan_id=policy.plan_id, service_code=policy.service_codes[0],
                       service_type=policy.service_type, received_at=policy.effective_date.isoformat())
        assert policy_candidates(**request) == [policy], policy.id
        for key, value in {
            "plan_id": "UNKNOWN", "service_code": "UNKNOWN", "service_type": "UNKNOWN",
            "received_at": (policy.effective_date - timedelta(days=1)).isoformat(),
        }.items():
            assert not policy_candidates(**{**request, key: value}), (policy.id, key)
        passages = list(bundled_policy_passages(dataset_root(), policy))
        queries = [f"{policy.title}. {c.text} {' '.join(c.required_documents)}" for c in policy.criteria]
        ranked = rank_passages(queries, passages, model.embed, limit=len(passages))
        for criterion, results in zip(policy.criteria, ranked, strict=True):
            pages = [item.page for item in results if item.document_id == policy.id]
            assert criterion.page in pages, criterion.id
            hits += criterion.page in pages[:4]
            total += 1
    print(f"{len(policies)} policies, {total} criterion pages found, top-four hits {hits}")


if __name__ == "__main__":
    main()
