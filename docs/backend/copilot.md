# How Copilot answers questions

## Questions about a case

Start at [`run()`](../../backend/app/workflows/copilot.py#L10). [`protect_questions()`](../../backend/app/agents/copilot/agent.py#L54) protects the current and previous questions individually. If input resembles instructions embedded in a document, processing stops for the current question or drops the affected context for a previous question.

The model selects tools in [`choose_tools()`](../../backend/app/agents/copilot/agent.py#L66). The workflow supports a standard path and an Agents SDK path. [`_run_read_tools()`](../../backend/app/workflows/copilot.py#L27) calls the selected local read operations. No tool here can record a physician’s signature.

## Where do cited answers come from?

[`retrieve()`](../../backend/app/workflows/copilot.py#L53) reads only the current analysis. `review_criteria` returns the recorded checklist, recommendation and accepted citations. For direct policy quotations, `policy_text` searches only the applied edition. For individual clinical questions, [`saved_sources()`](../../backend/app/agents/copilot/agent.py#L127) checks document membership and gives the selector up to four accepted quotes followed by up to four masked retrieval candidates. A candidate cannot change a criterion result. [`verified_excerpts()`](../../backend/app/agents/copilot/agent.py#L259) rejects unknown source numbers.

If the stored material is insufficient, [`rank_sources()`](../../backend/app/agents/copilot/agent.py#L211) uses BM25 and the configured encoders. With MedCPT reranking, it keeps two of six passages per group. Policy passages come from the exact library record used in the analysis, even after retirement. A missing or inconsistent library record cannot be replaced by another edition. Older page-only references are skipped when reconstructing candidates.

The system rejects nonexistent references. If the answer does not match a sentence in the candidate text, it uses the candidate text itself. Clinical citations include the document ID and page.

## Unavailable answers and final checks

For a policy quotation, the selector also receives the adjacent masked chunks on each retrieved page. This preserves conditions that begin before the highest-ranked paragraph. If the applied edition has no verified match, Copilot reports the gap without substituting a patient document or checklist.

For [eligible OpenAI failures](../../internal/engineering/openai-demo.md#failures-and-rollback), Copilot switches to Ollama for the remaining steps of the current question. The response includes `fallback_reason`. If the request still raises `AnalysisUnavailable`, the router’s [`_answer()`](../../backend/app/routers/copilot.py#L130) prepares a retry message without citations (`mode="fallback"`, `citations=[]`).

The workbench sends its displayed `document_version`. The API rejects stale requests before inference and rechecks the case, session and analysis before returning evidence. A changed case or analysis produces HTTP 409 or a streaming error with status 409. The workbench discards outdated exchanges and refreshes the case.

## Questions about the queue

For questions such as “How many expedited cases are approaching their deadlines?”, start at [`execute()`](../../backend/app/agents/copilot/queue_query.py#L99). [`case_filters()`](../../backend/app/agents/copilot/queue_filters.py#L165) sets the access scope and case conditions. [`time_filters()`](../../backend/app/agents/copilot/queue_filters.py#L198) sets deadline and time conditions. The workflow then searches and aggregates the results. The queue and Copilot both classify a fax with unconfirmed urgency as unverified for staff, even when its provisional deadline uses the standard schedule.

[Privacy and permissions](privacy-and-security.md) · [Client questions, code, and tests](client-qa.md)
