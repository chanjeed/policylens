# A guide to the PolicyLens backend

For a screen share, start with the relevant entry in [Client questions, code, and tests](client-qa.md). To explain whether AI approves cases, walk through these three steps.

1. [`finalize_review()`](../../backend/app/services/analysis/review.py#L123) recommends approval for cases that meet the requirements.
2. [`finish_job()`](../../backend/app/workers/case_analysis.py#L71) saves the recommendation and document version. The status at this point is `ready` or `needs_review`.
3. [`decide()`](../../backend/app/workflows/case_decision.py#L14) accepts reviewer signatures and finalizes the decision once all required signatures are present.

## Five workflows to demonstrate

| Workflow | Entry point | Branches to follow |
|---|---|---|
| Intake | [`_record_intake()`](../../backend/app/workflows/case_intake.py#L57) | Replay, link to an existing case, or create a case |
| AI review | [`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) | Missing policy, insufficient evidence, assessment and validation |
| Final decision | [`decide()`](../../backend/app/workflows/case_decision.py#L14) | Signature requirements, pending second review, finalization and audit |
| Policy extraction | [`process_policy_once()`](../../backend/app/workflows/policy_extraction.py#L12) | Claim work, extract criteria, save a draft on failure |
| Case Copilot | [`run()`](../../backend/app/workflows/copilot.py#L10) | Protect questions, select tools, answer with evidence |

## Workflow guides

| Topic | What to look for |
|---|---|
| [Architecture](architecture.md) | Responsibilities of the API, worker, and database |
| [From submission to signature](case-lifecycle.md) | Retries, duplicates, deadlines, and second reviews |
| [AI review](ai-analysis.md) | Retrieval, citation checks, validation by criterion, and recommendations |
| [Policy intake](policy-extraction.md) | PDF extraction, review, publication, and applicable editions |
| [Copilot](copilot.md) | Protecting questions and conversation history, tool selection, and sources |
| [Privacy and permissions](privacy-and-security.md) | Display restrictions, model inputs, and audit records |

## Demonstrate behavior with synthetic data

Run the following from the repository root with the API container already running. The tests show what happens when evidence does not support a required count and when a high-cost case requires a second signature.

```sh
docker compose exec -T api python -m pytest -q \
  tests/evals/test_decision_trace.py::test_pipeline_reports_count_override_without_exposing_the_cited_passage \
  tests/services/cases/test_core.py::test_high_cost_case_needs_distinct_physicians_on_current_version
```

Expect `2 passed`. These tests use synthetic data and fixed responses. Assess the clinical accuracy of the actual AI model separately.

## Maintaining this guide

Use `function_name()` as the visible label and `file.py#Lnumber` as the destination, pointing to the definition. Keep descriptive labels for test links in the question list and put the test function name in the link title. If line numbers change, run `python -m pytest -q tests/test_backend_guide.py` from `backend/` to locate the correct targets.

Keep workflow sequencing and branching in `app.workflows`. AI review starts at `app.workflows.case_analysis.analyze_case`. Import individual operations and types directly from their defining modules, such as `intake`, `passages`, `assessment`, and `review`, using their public names. Legacy names in `pipeline` preserve compatibility with existing callers. To time document reading and field extraction under load, `scripts/check_pipeline_load.py` replaces `_read_documents` and `_extract_fields`.
