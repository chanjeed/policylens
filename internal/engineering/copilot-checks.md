# Copilot checks

## Switching the single-agent engine and SSE

### Local demo on 2026-12-15

In this environment, `policylens-quality-1215-api-1` exposes ports 8000 and 3000 on loopback. `policylens-quality-1215-frontend-1` shares the API network namespace. This differs from standard Compose, so leave the existing database and networks running. Open http://127.0.0.1:3000 and check `/api/health`. Sign in again with a demo account on first use.

Phases 1–4 migrated the database from `0011` to `0013_decision_feedback`. The pre-migration backup is in the database container’s data directory at `$PGDATA/quality-pre-0013.UVErTY/db.dump`. When switching to the older application, retain the added tables and columns and leave the database at its current revision. For the existing demo, replace `docker compose exec -T api` in the [evaluation guide](../../backend/evals/README.md) with `docker exec policylens-quality-1215-api-1`.

To roll back, notify users of the interruption. Stop the new frontend and then the new API. Start the old API, followed by the old frontend. Both versions share ports and cannot run concurrently.

    docker stop policylens-quality-1215-frontend-1 policylens-quality-1215-api-1
    docker start policylens-ner-1215-api-1
    docker start policylens-ner-1215-frontend-1

To restore phases 1–4, first stop both older containers.

    docker stop policylens-ner-1215-frontend-1 policylens-ner-1215-api-1
    docker start policylens-quality-1215-api-1
    docker start policylens-quality-1215-frontend-1

Keep the same startup order when restoring service. Stop the old frontend and API before starting the new API and frontend. Verify `/api/health` on both ports and the OpenAI indicator in the UI. Reauthenticate the session. If you removed any containers, supply their secrets again.

`policylens-openai-eval-1215-worker-1` runs case analysis. It uses OpenAI `gpt-6-luna` when the [synthetic-only transmission conditions](openai-demo.md) are met, with local `all-minilm` embeddings. Check `provider`, `model` and `outcome` on case `model_call` audit records where `stage` is `generation`. DEMO-GPT-1215-A/B/K are confirmed OpenAI runs. DEMO-OAI-1215 ran locally before the version-matching fix.

Twenty synthetic policies are published. SYN-001 and SYN-009 retain the old version 1. Their bundled version 1 contents were republished as `1-eval1215`. Version mappings apply only to these two republications. All other definition fields, attachments and retrieval excerpts still undergo verification. To restore just the local worker, pause intake and wait for pending and running jobs to clear. Switch in the order below. Published criteria stay unchanged.

    docker stop policylens-openai-eval-1215-worker-1
    docker start policylens-c2-1215-worker-1

### Standard Compose configuration

The default uses legacy inference and an SSE display. To try the SDK, update backend dependencies from `pyproject.toml` and restart the API with `POLICYLENS_COPILOT_ENGINE=agents_sdk`. With Compose, prepare the standard demo environment and run `POLICYLENS_COPILOT_ENGINE=agents_sdk docker compose up -d --build api frontend`. Existing provider selection and synthetic-data restrictions still apply. Ollama must support streaming and tool calls at `/v1/chat/completions`.

The SDK selects an authorized read operation for each question. Existing services retrieve patient information and finalize the answer. SDK selection takes at most one turn. Legacy inference may still run for evidence selection or sentence ordering. Queue pagination skips inference. External model checks may incur charges.

Both screens append `/stream` to their existing POST paths. Events arrive in order as `started`, `status`, `result` and `done`. An `error` or early disconnect leaves the answer out of the history. The text and citations arrive together after reauthentication. **Stop** ends reception. Retry manually using the question retained in the input field. Synchronous processing may continue until the active read returns.

To roll back, restart the API with `POLICYLENS_COPILOT_ENGINE=legacy`. To restore the JSON display, rebuild the frontend with `POLICYLENS_COPILOT_STREAMING=false` in Compose. For direct builds use `NEXT_PUBLIC_COPILOT_STREAMING=false`. No database migration is required.

Run `.venv/bin/python -m pytest -q -k copilot` in the backend. In the frontend, use Node 24 to run `node --test tests/copilot-stream.mjs` and `node tests/copilot-proxy.mjs`. Stop the Next.js development server in the same working tree before the latter test. Confirm that the first event arrives before the mock API finishes.

**Synthetic demo only.** Never enter real personal information. Submitting a question in the OpenAI configuration incurs charges. The displayed answer cannot confirm masking of outbound content. Use the automated privacy checks below.

## From the queue to case details

Sign in as Nurse and start a new conversation. Clear the list filters for comparison. The search covers all cases visible to the user. Results vary with time and data.

| Step | Question or action | Expected result |
|---|---|---|
| 1 | Which cases have 6d left before deadline? | Only unfinished cases displaying 6d remaining appear. Zero results are acceptable. |
| 2 | Only Wound Care case | Keep the first filter and restrict matches to Wound Care. If empty, retry with a service listed in step 1. |
| 3 | How many? | The count matches all results from step 2, including subsequent pages. |
| 4 | Show me the earliest one | The case with the earliest deadline from step 2 appears. |
| 5 | How many cases did we receive this week by status? | The scope resets to all receipts this week. Status counts sum to the total. |
| 6 | Which cases are due within 6 days? | Include upcoming deadlines within six days and exclude overdue cases. This differs from the displayed day count in step 1. |
| 7 | Show open cases, 2 per page | With at least three matches, **Next page** retrieves more results without further inference. |
| 8 | Select **New conversation** | Previous search and history disappear. |
| 9 | Open an analyzed case and ask “What clinical evidence is missing?” | The answer covers only the current case. Open any citations and verify the page and text. |
| 10 | Switch to an account with different permissions | Conversation history resets and inaccessible cases stay hidden. |

## Check without external transmission

Run these commands from the backend directory. The first uses synthetic data and mocks to check name matching, preservation of service names and zero OpenAI calls when database or NER checks fail.

~~~sh
python -m pytest -q tests/privacy/test_db_names.py tests/privacy/test_local_ner.py tests/integrations/test_openai_copilot.py tests/api/test_queue_conversation.py
~~~

Run the next command if local Ollama has `qwen2.5:7b` installed and is reachable from the API environment. It tests actual model output using synthetic English and Japanese names and medical terms.

~~~sh
LIVE_COPILOT_NER=1 python -m pytest -q tests/privacy/test_local_ner.py
~~~

Database matching covers only extracted name fields. It never reconstructs names from IDs. Local named entity recognition (NER) is probabilistic and may miss unregistered names. Transmission stops if any inspected string exceeds 6,000 UTF-8 bytes or the inference result cannot be validated.
