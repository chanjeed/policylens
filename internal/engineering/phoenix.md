# Investigate policy extraction, case analysis and search failures in Phoenix

Tracing covers policy extraction, case analysis and post-publication indexing by the worker, plus administrator policy searches. It excludes queue time. PolicyLens remains the system of record for audits.

## Enable local tracing

Follow the [README startup instructions](../../README.md#run-locally) to build the latest API image and prepare the models and services. The worker uses the same image. Wait for running jobs to finish, then work from the repository root in the same shell and Compose project. Changing the export destination recreates the API and worker and may interrupt active requests.

1. On first use, run `docker compose --profile phoenix pull phoenix` where external registry access is approved. Skip this if the image is already available locally.
2. Start Phoenix. If host port 6006 is busy, run `export POLICYLENS_PHOENIX_PORT=16006` first to change only the browser port.

   ```sh
   docker compose --profile phoenix up --no-build --pull never -d phoenix
   ```

3. Once [Phoenix](http://127.0.0.1:6006) opens, enable OTLP/HTTP export for the API and worker. Inter-container traffic always uses port 6006. The default destination is empty, so starting Phoenix alone leaves tracing disabled.

   ```sh
   export POLICYLENS_PHOENIX_ENDPOINT=http://phoenix:6006/v1/traces
   docker compose up --no-deps --no-build --pull never -d api worker
   ```

Phoenix communicates with the API and worker over a dedicated internal network. Only Phoenix also connects to the UI bridge and exposes one HTTP port on host loopback. The UI and ingestion endpoint share this unauthenticated port. Use synthetic data on a trusted development machine only. Never forward or share the port.

## Check tracing with a synthetic PDF

1. In [PolicyLens](http://127.0.0.1:3000), open **System Admin → Policy library → Upload policy**. Set **Source** to **Synthetic** and use **Upload PDF** to register the [synthetic lumbar MRI policy](../../dataset/synthetic_policies/pdf/SYN-001_v1_Lumbar_MRI.pdf). This leaves a draft in the test database. Publication is optional.
2. A few seconds after extraction ends, open the latest `policy.extract` under **Projects → policylens** in Phoenix. For concurrent runs, match the internal UUID in the policy detail URL to `policy_version_id`. Early failures can skip later steps.
3. Compare durations and outcomes in the timeline. For multiple `ollama.chat` spans, inspect each `attempt` and identify failures. A readable PDF can produce a saved draft even if a child step fails. Check AI suggestion generation separately.

| Step | What to check |
| --- | --- |
| `policy.pdf` | PDF reading, any OCR, page and character counts |
| `policy.select` | Pages selected for the model and resulting input size |
| `policy.prepare` | Model request preparation |
| `ollama.chat` | Response wait per attempt and token counts when available |
| `policy.schema` | Response structure validation |
| `policy.verify` | Verification against source text and number of criteria |
| `policy.save` | Persistence of extraction results and processing status |

## Track progress in step 3

During **3. Analyze policy and prepare draft**, search Phoenix **Spans** for `policy.progress`. The parent `policy.extract` and individual `ollama.chat` spans arrive after they finish. While processing continues, refresh the list and inspect the latest `policy.progress` attributes. Batch export can add a few seconds of delay.

- The worker records progress at the start of each attempt and about every 15 seconds. Match on `policy_version_id`.
- `attempt=1` indicates initial analysis (analyzing) and `attempt=2` indicates a retry (retrying). `elapsed_seconds` measures the current attempt and resets to zero on retry.
- OK on a progress span means the observation completed. Percent complete and remaining time are unavailable. Check `policy.extract` for the final outcome.

## Distinguish delays from failures

For public documents, CMS materials and long synthetic documents, the worker classifies source candidates in batches with a 320-token output limit per batch. On failure or budget exhaustion, inspect `unclassified_count` and `skipped_batches` in `policy.verify`. Some candidates may remain unclassified even if the parent reports OK.

Short synthetic documents have a 2,560-token output limit. If `done_reason` is `length` and `policy.schema` fails, generation may have stopped midway through the JSON.

- **Slow model response.** In `ollama.chat`, compare `load_duration` (model loading), `prompt_eval_duration` (input processing) and `eval_duration` (output generation). Divide nanoseconds by one billion for seconds. Input and output token counts are `prompt_eval_count` and `eval_count` respectively.
- **No suggestions after about 20 minutes.** Check `attempt=1` and `attempt=2` in the same trace. Each policy extraction attempt waits up to 600 seconds for a response. The processing lease lasts 25 minutes. A parent `error_code` of `suggestions_timeout` means both attempts timed out. No response statistics remain. If the PDF text is available, `policy.save` records `status` as `draft`.
- **Response received without suggestions.** Check whether `policy.schema` failed on response format or `policy.verify` failed during source verification.

Attributes include internal policy version UUID, revision, model name, counts, durations, status and error categories. Verify that they exclude file names, PDF text, prompts, model response text, exception messages and patient or case identifiers.

## Inspect case analysis and search

Submitting a synthetic case creates a `case.analysis` trace each time a worker claims the job. Reruns have separate traces. Case identifiers are excluded, so correlate by processing time. When an administrator selects **Test search** in policy details, the API produces a `rag.search` span.

| Step | What to check |
| --- | --- |
| `case.run` | Document reading in `case.documents`, retrieval, assessment in `case.assess` and checks in `case.validate`. The run ends early if the policy or documents are missing. |
| `case.save` | Save operation and transaction. Confirm final case status in the PolicyLens audit record. |
| `rag.retrieve` | Evidence count and policy search path. Values include `indexed` for saved indexes, `on_demand` for per-request search and `no_evidence` for missing evidence. |
| `rag.index` | Processing after claiming an indexing job. `ready` means complete and `retrying` means awaiting retry. Check worker logs for model configuration errors before claim. |
| `rag.search` | In addition to `indexed` and `on_demand`, `keyword` identifies long-text keyword searches and `fallback` identifies an alternative search after hybrid search fails. |
| `rag.lookup` | `hit` means the index was available, even with zero results. |
| `rag.rank` / `rag.rerank` | Candidate ranking and optional reranking when configured |
| `embedding.batch` | Input count and duration. For Ollama, check each `ollama.embed` attempt. Splitting and reprocessing long text sets `fallback`. |

A successful retry can leave the parent OK even if the first attempt reports ERROR. Traces exclude search terms, case IDs, vectors and decision details.

## Compare Ollama CPU, memory and inference speed

For a completed response, `ollama.chat` reports input throughput as `prompt_tokens_per_second` and generation throughput as `output_tokens_per_second`. Each divides the token count by seconds for that phase, excluding model loading. Timeouts and missing statistics leave throughput unavailable.

To observe load during a timeout, run the following in a second terminal before starting extraction. The host needs the Docker CLI and Python 3.12 or newer with backend dependencies installed. Start at the repository root. Adjust the container name to match your project and the port to match the Phoenix host port.

```sh
docker ps --format '{{.Names}}' | grep 'ollama-1$'
cd backend
POLICYLENS_PHOENIX_ENDPOINT=http://127.0.0.1:6006/v1/traces \
  .venv/bin/python -m app.observability.resource_monitor --container policylens-ollama-1 --interval 5
```

Start extraction when numbers appear on standard output. Add `--once` for one sample or stop continuous monitoring with Ctrl+C. Without an endpoint, the monitor writes only to standard output. It uses the local Unix socket and accepts only `policylens-ollama-1` or `policylens-*-ollama-1`. A Docker read failure produces a warning and skips that sample.

In Phoenix **Spans**, inspect `ollama.resources` observations from the inference period. Each observation has an independent trace with no request association. Since container names are omitted, monitor one container at a time per Phoenix instance.

- `cpu_percent` counts one logical CPU as 100%. Multiple cores can exceed 100%.
- `memory_bytes` and `memory_limit_bytes` are estimates converted from rounded Docker values. `memory_percent` is the usage percentage reported by Docker. Docker Desktop limits may reflect virtual machine capacity.
- Short peaks may fall between samples. Check overlapping tasks and model loading times before attributing latency to CPU or memory utilization.

## Stop Phoenix and restore defaults

Phoenix uses 128 MiB of temporary storage. **Stopping Phoenix erases traces.** Complete your checks first. To test behavior during downtime, run only the following command initially, then upload [another synthetic policy](../../dataset/synthetic_policies/pdf/SYN-002_v1_Cataract_Extraction.pdf). Verify that PolicyLens still shows extraction results when trace export fails.

```sh
docker compose --profile phoenix stop phoenix
```

Once jobs and requests finish, clear the endpoint and restore the standard API and worker configuration. Stopping Phoenix alone leaves export configured.

```sh
unset POLICYLENS_PHOENIX_ENDPOINT
docker compose up --no-deps --no-build --pull never -d api worker
```
