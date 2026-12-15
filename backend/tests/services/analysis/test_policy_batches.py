from datetime import date
from unittest.mock import Mock

from app.services.analysis.assessment import assess_criteria
from app.services.policies.library import Definition, publish
from app.services.policies.search import Criterion, Policy
from app.database.models import PolicyVersion


def test_publish_and_assess_large_policy():
    rules = [dict(id=f"C{i}", text="Check record", page=1,
                  any_of=list("ABCDE") if i < 5 else []) for i in range(128)]
    definition = Definition(source="cms", policy_id="TEST", title="Test", version="1",
                            plan_id="TEST", service_codes=["A"], effective_date=date.today(), criteria=rules)
    row = PolicyVersion(status="draft", definition=definition.checked(["Policy"]), pages=["Policy"])
    publish(Mock(scalar=Mock(return_value=None)), row)
    assert row.status == "published"
    criteria = tuple(Criterion(**rule) for rule in row.definition["criteria"])
    policy = Policy("TEST", "1", "TEST", "Test", "", ("A",), "", date.today(), "", "", criteria)
    calls = []

    def generate(schema, *, payload, **kwargs):
        ids = [item["criterion_id"] for item in payload["criteria"]]
        calls.append(ids)
        return schema(findings=[dict(criterion_id=key, result="unclear", source="") for key in ids])

    result = assess_criteria(policy, [], [[]] * 128, [[]] * 128, model=Mock(generate=generate),
                             identifiers=(), reference=None, titles=(), audit=None)
    assert len(calls[0]) == 20
    assert all(len(batch) <= 24 and len({key.split("-")[0] for key in batch}) <= 12 for batch in calls)
    expected = [f"C{i}-{j}" for i in range(5) for j in range(1, 6)] + [f"C{i}" for i in range(5, 128)]
    assert [item.criterion_id for item in result.findings] == expected
