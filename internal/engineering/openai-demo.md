# Using the OpenAI API with synthetic data

**Providing an OpenAI key to `make start` or `make restart` enables paid OpenAI API calls for both the worker and Copilot.**
Before startup, confirm that the environment contains only synthetic data, verify that the queue is empty, and set
`OPENAI_API_KEY` from your secret manager. Eligible queued jobs and incoming faxes after startup can incur charges.
Run `env -u OPENAI_API_KEY make start` and press Enter at the prompt to switch both services back to Ollama. Use the individual configurations below to enable only one service.

Standard Compose uses Ollama. With the dedicated override, the worker prefers the OpenAI Responses API only for the inputs listed below. API calls incur charges. Never use this configuration in an environment that handles real patient data.

| Operation | Data eligible for external processing |
|---|---|
| Case criteria matching and evidence selection for clinical summaries | Masked excerpts only when all attachments match the bundled synthetic case PDFs and the registered definition matches the verified catalog with a pinned source PDF |
| Insurance policy extraction | Masked text from hash-verified synthetic PDFs and public CMS LCDs |
| OCR, embeddings, database searches and drafts of requests for additional documentation | Always local |
| Copilot chat | Masked questions, recent context, aggregates or evidence excerpts only in a synthetic demo with the dedicated configuration below |

## Enable Copilot only

In a synthetic-only environment, supply an approved key through your secret manager as `OPENAI_API_KEY`. Keep the key out of commands and the repository. This override gives the API access to the secret and outbound connectivity. Worker configuration is independent.

~~~sh
docker compose -f compose.yaml -f ops/openai-copilot.compose.yaml up -d --build --no-deps api
~~~

Apply the changes to the frontend too. Look for **AI assisted · OpenAI** in the response to verify the provider. The default model is `gpt-6-luna`. The API service requires `POLICYLENS_COPILOT_PROVIDER=openai` and enabled demo accounts. Changing only the worker configuration leaves chat unchanged.

Each question incurs one paid request for tool selection and, if needed, another for evidence selection. Requests always use the Responses API with `store=false`. Use a demo environment where all free text and database content are synthetic. Masking cannot guarantee complete anonymization. The worker’s PDF hash checks do not apply to chat. Never enter real patient information. Case embeddings still use Ollama.

Copilot can continue with Ollama after eligible failures. If the alternate model fails or produces invalid output, the reviewer receives a retry notice. In the case list, the model selects a validated read operation. The API returns search results and aggregates. Pagination buttons make no model calls. To restore the default configuration, recreate the API with `docker compose -f compose.yaml up -d --no-deps --force-recreate api`.

File names and UI categories alone cannot authorize transmission. Modified files and unverified versions stay local. When synthetic data changes, review its contents and provenance before updating the [verification values](../../backend/app/libs/ai/provenance.py).

## Enable the worker

Follow the [standard setup](../../README.md#run-locally) to build the updated image and prepare both local models and the database. Verify that this synthetic-only environment has an empty queue. Eligible jobs waiting at startup can incur charges immediately.

Use your secret manager to set the shell variable `OPENAI_API_KEY` to an organization-approved key. Compose mounts the secret only in the worker. Keep the key out of the repository and shell history. The dedicated network allows outbound traffic from the worker. Configure destination restrictions separately.

The worker and Copilot default to `https://api.openai.com/v1`. To use an approved gateway, replace the example URL in `export POLICYLENS_OPENAI_BASE_URL=https://gateway.example/team/v1` with its HTTPS URL before startup and recreate the affected containers. The client appends `/responses`. Empty values, credentials, queries and fragments are invalid. The destination receives the bearer key and inputs, so verify the dedicated key and retention policy. The gateway must support Responses API Structured Outputs, Copilot streaming and function calling. To revert, unset the variable, restore the previous key and recreate the containers.

~~~sh
docker compose -f compose.yaml -f ops/openai-demo.compose.yaml up --no-build --pull never --no-deps -d worker
~~~

The default model is `gpt-6-luna`. Only this model uses `reasoning.effort` set to `low`. To switch, set `POLICYLENS_OPENAI_MODEL` to a model supporting Structured Outputs before startup and review its rates. Requests use `store=false` and exclude web search and external tools. This setting guarantees neither zero retention nor BAA coverage. Production use requires a separate review of the contract, covered organization, retention settings, permissions and auditing. See [covered features](https://help.openai.com/articles/20001069).

## Costs and comparative evaluation

Set contractual rates in USD per million tokens before startup to record estimated costs in the audit event’s `estimated_cost_nano_usd` field. Divide by one billion to obtain USD.

- `POLICYLENS_OPENAI_INPUT_USD_PER_MILLION`
- `POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION`
- `POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION` defaults to the standard input rate.

Treat cost as unknown when rates or usage are unavailable. Start by comparing one synthetic case per configuration on the same worker. **The second command calls the paid API.**

~~~sh
docker compose exec -T -e POLICYLENS_GENERATION_PROVIDER=ollama worker python -m evals.run_quality --case-limit 1
docker compose exec -T worker python -m evals.run_quality --case-limit 1
~~~

Check `runs[].generation.models` for the actual providers and success counts. Once the budget is approved, remove `--case-limit 1` from both commands to compare the same 200 cases. Separate errors, `fallback_cases` and `local_only_cases`. Do not attribute mixed results to a single model.

## Failures and rollback

Copilot and the worker can fall back to Ollama on missing or invalid credentials, HTTP 401, 408, 429 or 5xx, timeouts and transport failures. Both providers receive masked input. HTTP 403, safety refusals, invalid output and masking failures stop the request. Copilot also stops on cancellation or an interrupted tool selection that already produced a selection.

Copilot switches only the failed step and any remaining model calls for that question. The worker handles each eligible generation call independently. Later questions and jobs can attempt OpenAI again. The circuit breaker remains a production design decision. Use local-only mode during a prolonged outage.

Verify the actual provider and `fallback_reason` in the audit events. A successful local Copilot answer has `provider=ollama`. A retry message has `mode=fallback` and does not demonstrate successful local inference. Clinical criteria assessed through fallback carry the `local_model_fallback` review flag and require manual review. Verify the citations before signing. Keep results for the two models separate in quality reports.

Once active jobs finish, recreate the worker with the standard configuration.

~~~sh
docker compose -f compose.yaml up --no-build --pull never --no-deps -d --force-recreate worker
unset OPENAI_API_KEY
~~~
