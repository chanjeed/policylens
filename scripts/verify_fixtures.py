"""Verify the checked-in, synthetic policy and evaluation fixtures."""

import json
from collections import Counter
from pathlib import Path


def verify_fixtures(root: Path) -> tuple[int, int]:
    manifest = json.loads((root / "policy_manifest.json").read_text())
    cases = json.loads((root / "evaluation/labelled_cases.json").read_text())
    policies = {(policy["policy_id"], policy["version"]) for policy in manifest}
    if len(policies) != len(manifest) or len(policies) < 20:
        raise ValueError("Expected at least 20 distinct policy versions")
    for policy in manifest:
        if not (root / policy["path"]).is_file():
            raise ValueError(f"Policy PDF is missing: {policy['policy_id']}")
    case_counts = Counter(case["case_id"] for case in cases)
    if len(cases) != 200 or any(count != 1 for count in case_counts.values()):
        raise ValueError("Expected 200 uniquely identified evaluation cases")
    for case in cases:
        if (case["policy_id"], case["policy_version"]) not in policies:
            raise ValueError(f"Unknown policy for case: {case['case_id']}")
        if not (root / case["attachment"]).is_file():
            raise ValueError(f"Attachment is missing: {case['case_id']}")
    return len(policies), len(cases)


if __name__ == "__main__":
    dataset = Path(__file__).resolve().parents[1] / "dataset" / "synthetic_policies"
    policy_count, case_count = verify_fixtures(dataset)
    print(f"Verified {policy_count} policy versions and {case_count} evaluation cases")
