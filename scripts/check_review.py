"""M11: check four real-model review paths using synthetic policy labels."""
import json

from app.services.analysis.pipeline import analyze_case
from app.database.session import engine
from app.libs.ai.model_client import AnalysisUnavailable
from evals.run_quality import DATASET, measure


def main():
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Run against the migrated PostgreSQL stack")
    cases = json.loads((DATASET / "evaluation/labelled_cases.json").read_text())
    lookup = {case["case_id"]: case for case in cases}
    failed = []
    for variant in ("A", "E", "H", "D"):
        case_id = f"CASE-SYN-001-{variant}"
        report = measure([lookup[case_id]], DATASET, "fts", analyze_case, unavailable=(AnalysisUnavailable,))
        print(case_id, report["criterion_agreement"], report["gold_citation_agreement"],
              report["case_p95_seconds"], report["errors"], flush=True)
        if report["failed_cases"] or report["gold_citation_agreement"]["rate"] != 1:
            failed.append(case_id)
    if failed:
        raise SystemExit(f"Review check failed for {failed}")


if __name__ == "__main__":
    main()
