"""Offline audit of synthetic labels against the actual packaged PDF pages."""

from collections import Counter
import json

from pypdf import PdfReader

from evals.run_quality import DATASET


def test_reviewed_clinical_evidence():
    labels = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())
    cases = {row["case_id"]: row for row in labels}
    for policy, suffixes in [("006", "FGJK"), ("011", "AFGJK"), ("019", "A")]:
        for suffix in suffixes:
            case = cases[f"CASE-SYN-{policy}-{suffix}"]
            clinical = case["expected_criteria"][1]
            assert clinical["result"] == "unclear" and clinical["citation"]
            assert case["expected_recommendation"] == "pend_for_review"
    for key in ("CASE-SYN-006-A", "CASE-SYN-019-K"):
        assert cases[key]["expected_criteria"][1]["result"] == "met"


def pages(path):
    return {
        number: " ".join(page.extract_text().split())
        for number, page in enumerate(PdfReader(DATASET / path).pages, 1)
    }


def test_synthetic_dataset_audit():
    manifest = json.loads((DATASET / "policy_manifest.json").read_text())
    policies = {(p["policy_id"], p["version"]): p for p in manifest}
    assert len(policies) == len(manifest) == 20
    for policy in manifest:
        source = pages(policy["path"])
        assert len({c["criterion_id"] for c in policy["criteria"]}) == 3
        for rule in policy["criteria"]:
            assert rule["criterion_text"] in source[rule["page"]], rule["criterion_id"]

    seen = set()
    for filename, count in [("labelled_cases", 20), ("edge_cases", 5)]:
        labels = json.loads((DATASET / "evaluation" / f"{filename}.json").read_text())
        assert Counter(c["policy_id"] for c in labels) == {
            f"SYN-{n:03}": 10 for n in range(1, count + 1)
        }
        for case in labels:
            key = case["case_id"]
            assert key not in seen, key
            seen.add(key)
            policy = policies[case["policy_id"], case["policy_version"]]
            assert case["plan_id"] == policy["plan_id"], key
            assert case["service_code"] in policy["service_codes"], key
            assert case["attachment"] == f"evaluation/attachments/{key}.pdf"
            source = pages(case["attachment"])
            assert key in source[1], key
            criteria = case["expected_criteria"]
            assert [c["criterion_id"] for c in criteria] == [
                rule["criterion_id"] for rule in policy["criteria"]
            ], key
            results = {c["result"] for c in criteria}
            assert results <= {"met", "not_met", "unclear"}, key
            expected = "approve" if results == {"met"} else "pend_for_review"
            assert case["expected_recommendation"] == expected, key
            for criterion in criteria:
                quote = criterion["citation"]
                if quote is None:
                    assert criterion["result"] == "unclear", key
                    continue
                assert quote["path"] == case["attachment"], key
                assert quote["excerpt"].strip() and quote["excerpt"] in source[quote["page"]], key
