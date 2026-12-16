from pathlib import Path
import json

from evals.run_quality import DATASET, citation_exists, measure, passes_gate


def test_report_scores_grounded_approval_against_packaged_label():
    labels = json.loads((DATASET / "evaluation" / "labelled_cases.json").read_text())
    label = next(row for row in labels if row["case_id"] == "CASE-SYN-001-A")

    def annotated_sample(**kwargs):
        assert kwargs["search_mode"] == "bm25"
        assert kwargs["documents"][0]["id"] == label["attachment"]
        return {
            "policy": {"id": label["policy_id"], "version": label["policy_version"]},
            "recommendation": "approve",
            "retrieval": {
                item["criterion_id"]: [
                    {"document_id": item["citation"]["path"], "page": item["citation"]["page"]}
                ]
                for item in label["expected_criteria"]
            },
            "criteria": [
                {
                    "criterion_id": expected["criterion_id"],
                    "result": expected["result"],
                    "citation": {
                        "document_id": expected["citation"]["path"],
                        "page": expected["citation"]["page"],
                        "excerpt": expected["citation"]["excerpt"],
                    },
                }
                for expected in label["expected_criteria"]
            ],
        }

    summary = measure([label], Path(DATASET), "bm25", annotated_sample)
    assert summary["criterion_agreement"]["rate"] == 1.0
    assert summary["valid_met_citations"]["rate"] == 1.0
    assert summary["gold_citation_agreement"]["rate"] == 1.0
    assert summary["retrieval_recall_at_4"]["rate"] == 1.0
    assert summary["unsupported_approvals"] == 0
    # A single annotated fixture verifies scoring only. The release gate needs 200 cases.
    assert not passes_gate(summary)

    def pending(**kwargs):
        sample = annotated_sample(**kwargs)
        sample["recommendation"] = "manual_review"
        sample["criteria"][1]["result"] = "unclear"
        return sample

    report = measure([label], Path(DATASET), "bm25", pending)
    assert report["false_pends"] == [{
        "case_id": label["case_id"], "criterion_mismatches": {"SYN-001-C2": "unclear"},
        "review_flags": [], "missing_field_count": 0, "policy_correct": True,
    }]


def test_citation_provenance_checks_document_page_and_exact_excerpt():
    pages = ["The note documents six completed weeks."]
    citation = {"document_id": "example", "page": 1, "excerpt": "six completed weeks"}
    assert citation_exists(citation, "example", pages)
    assert not citation_exists({**citation, "page": 2}, "example", pages)
    assert not citation_exists({**citation, "document_id": "other"}, "example", pages)
    assert not citation_exists({**citation, "excerpt": "twelve weeks"}, "example", pages)
