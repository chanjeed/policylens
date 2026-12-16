# How to verify the evidence behind an AI recommendation

[`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) starts the workflow. For each criterion, it retrieves relevant passages and sends the candidates to the model for assessment. This approach is called retrieval-augmented generation (RAG).

## 1. Which documents and policy apply?

[`prepare_review()`](../../backend/app/services/analysis/pipeline.py#L60) extracts fields from the documents and [`scrub_pages()`](../../backend/app/services/analysis/intake.py#L136) masks identifiers. If the system cannot select exactly one [applicable policy](policy-extraction.md), it adds `applicable_policy` to the missing fields and stops assessment. [`build_passages()`](../../backend/app/services/analysis/passages.py#L35) splits the text into passages while retaining page numbers and document IDs.

## 2. What does the model receive?

[`retrieve()`](../../backend/app/services/analysis/retrieval.py#L30) searches patient documents first. [`fuse()`](../../backend/app/services/policies/search.py#L293) combines lexical and vector rankings. By default, the system keeps the top four results. With MedCPT reranking enabled, it selects four of six. If no criterion has patient evidence, it skips policy retrieval and AI assessment.

Follow these three stages to see which parts of the policy PDF the system searches and which passages reach the review model.

1. **Search scope.** [`load_rules()`](../../backend/app/services/analysis/passages.py#L68) splits the entire PDF into passages for bundled synthetic policies. For library policies, it uses the cited and supplemental pages referenced across all criteria in the selected edition.
2. **Search results.** [`retrieve()`](../../backend/app/services/analysis/retrieval.py#L30) ranks candidates for each criterion. For library policies it uses the saved index when available and searches on demand only when the index is unavailable. An empty result from the index does not trigger a second search.
3. **Review model input.** [`_model_input()`](../../backend/app/services/analysis/assessment.py#L114) sends up to two top policy excerpts per criterion from its cited and supplemental pages. For alternatives, it uses each alternative’s text. [`assess_criteria()`](../../backend/app/services/analysis/assessment.py#L151) batches alternatives together and maps the model’s patient document reference numbers back to the source text. It evaluates clinical findings on continuation pages of the same submission separately from attachment presence. It does not infer test type or body site from a document name.

## 3. Why can validation change a model’s finding of `met`?

Consider a case where the visit count falls short but the model reports that the criterion is met.

1. [`validate_path()`](../../backend/app/services/analysis/evidence.py#L21) checks citations against the candidate passages. Duplicate answers, missing answers, and invalid citations produce `unclear`, with distinct reasons available for logging.
2. [`evaluate_support()`](../../backend/app/services/analysis/clinical_rules.py#L16) checks for negation and contradictions. If [`count_supported()`](../../backend/app/services/analysis/numeric_rules.py#L14) cannot verify the required quantity, the result becomes `unclear` with reason `unsupported_count`.
3. [`validate_criteria()`](../../backend/app/services/analysis/review.py#L29) combines the results for alternatives. Any satisfied alternative yields `met`, all unsatisfied yields `not_met`, and all other combinations yield `unclear`. When requested, it adds the model response, validated value, and reason to the decision trace.
4. [`finalize_review()`](../../backend/app/services/analysis/review.py#L123) recommends approval only when there is at least one criterion, all criteria are satisfied, no fields are missing, no review flags remain, and no further clinical corroboration is required. Non-synthetic policies carry a human review flag.

[Reviewer signatures](case-lifecycle.md) · [Client questions, code, and tests](client-qa.md)
