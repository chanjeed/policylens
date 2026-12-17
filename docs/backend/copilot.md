# How Copilot answers questions

## Questions about a case

Start at [`run()`](../../backend/app/workflows/copilot.py#L11). [`protect_questions()`](../../backend/app/agents/copilot/agent.py#L52) protects the current and previous questions individually. If input resembles instructions embedded in a document, processing stops for the current question or drops the affected context for a previous question.

The model selects tools in [`choose_tools()`](../../backend/app/agents/copilot/agent.py#L64). The workflow supports a standard path and an Agents SDK path. [`_run_read_tools()`](../../backend/app/workflows/copilot.py#L28) calls the selected local read operations. No tool here can record a physician’s signature.

## Where do cited answers come from?

[`retrieve()`](../../backend/app/workflows/copilot.py#L54) checks the analysis for the current version and the case’s document IDs, then searches clinical records and policy text separately. If it finds no candidates, it uses criterion results. Otherwise, the model chooses reference numbers and [`verified_excerpts()`](../../backend/app/agents/copilot/agent.py#L190) verifies them against the original passages.

The system rejects nonexistent references. If the answer does not match a sentence in the candidate text, it uses the candidate text itself. Clinical citations include the document ID and page.

## Unavailable answers and final checks

For [eligible OpenAI failures](../../internal/engineering/openai-demo.md#failures-and-rollback), Copilot switches to Ollama for the remaining steps of the current question. The response includes `fallback_reason`. If the request still raises `AnalysisUnavailable`, the router’s [`_answer()`](../../backend/app/routers/copilot.py#L121) prepares a retry message without citations (`mode="fallback"`, `citations=[]`).

The system reauthenticates the session before returning either response. It rejects the answer with `401` if it cannot verify the original user and permissions, or `409` if the refreshed case has a different document version or member ID or has merged into another case. It audits the reason. Successful checks produce an audit record of question category, document version, citation count, and response mode before delivery. Retry messages use category `unavailable`.

## Questions about the queue

For questions such as “How many expedited cases are approaching their deadlines?”, start at [`execute()`](../../backend/app/agents/copilot/queue_query.py#L94). [`case_filters()`](../../backend/app/agents/copilot/queue_filters.py#L164) sets the access scope and case conditions. [`time_filters()`](../../backend/app/agents/copilot/queue_filters.py#L198) sets deadline and time conditions. The workflow then searches and aggregates the results.

[Privacy and permissions](privacy-and-security.md) · [Client questions, code, and tests](client-qa.md)
