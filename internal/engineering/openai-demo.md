# Using the OpenAI API with synthetic data

**`make up` enables paid OpenAI API calls for both the worker and Copilot.**
Before startup, confirm that the environment contains only synthetic data, verify that the queue is empty, and set
`OPENAI_API_KEY` from your secret manager. Eligible queued jobs and incoming faxes after startup can incur charges.
Run `make up-local` to switch both services back to Ollama. Use the individual configurations below to enable only one service.

Standard Compose uses Ollama. With the dedicated override, the worker prefers the OpenAI Responses API only for the inputs listed below. API calls incur charges. Never use this configuration in an environment that handles real patient data.

| Operation | Data eligible for external processing |
|---|---|
| Case criteria matching and evidence selection for clinical summaries | Masked excerpts only when all attachments match the bundled synthetic case PDFs and both review criteria and retrieval results match the bundled versions |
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

After a network failure or invalid output, Copilot preserves the question and prompts the user to retry manually. In the case list, Responses API function calling selects one tool. The API returns search results and aggregates. Pagination buttons make no model calls. To restore the default configuration, recreate the API with `docker compose -f compose.yaml up -d --no-deps --force-recreate api`.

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

The worker falls back to Ollama for connectivity failures and HTTP 408, 429 or 5xx responses. Authentication errors, refusals and invalid formats do not trigger fallback generation. Existing job retries may call the API again. Check the model and outcome for each attempt in the audit events. Humans retain final decision authority.

Once active jobs finish, recreate the worker with the standard configuration.

~~~sh
docker compose -f compose.yaml up --no-build --pull never --no-deps -d --force-recreate worker
unset OPENAI_API_KEY
~~~
