# Synthetic evaluation

## System Admin → AI Quality → DeepEval

Apply migrations through 0017_deepeval_counts before starting the single-process API.
Back up the database first. Rolling back application code can leave this
table and nullable score_counts column in place. Downgrade refuses to drop recorded counts.

Each new completed run shows criterion-level pass rates, passed counts and
below-threshold counts for each metric. Thresholds start at 50% and accept
whole percentages from 0 to 100 inclusive. A criterion passes at equality.
Changing the threshold recalculates the display locally without paid requests.
Leaving the run resets the thresholds. These diagnostics do not change the
release gate. Legacy averages cannot recover counts and remain visible alone.

On a controlled synthetic host, select OpenAI during `make start` or
`make restart` to include DeepEval automatically. Ollama mode keeps history
available with paid execution disabled. Direct Compose users must include
`-f ops/deepeval.compose.yaml` after `-f compose.yaml` for build and startup.
Supply OPENAI_API_KEY through the existing secret mechanism. The judge defaults
to gpt-6-luna. Set POLICYLENS_DEEPEVAL_JUDGE to override it with an approved
DeepEval-compatible OpenAI GPT model ID. Rebuild the API image
with both extras and mount the three reviewed MedCPT checkpoints. The review
model is the server release model (gpt-6-luna). Restart after configuration
or fixture changes. Do not enable paid calls on a shared passwordless demo.

The combined Docker build installs retrieval in the API interpreter and
evaluation in `/opt/deepeval`. Their Click requirements conflict. For each
Core case the review process sends a JSON batch to the scoring interpreter
over stdin and reads scores from stdout. Local readiness checks do not
establish model access. Verify the judge with the project's OpenAI model
metadata endpoint before confirming a paid run.

For gpt-6-luna the judge uses OpenAI Responses with low reasoning effort,
storage disabled, a 300-second SDK timeout and no automatic SDK retries.
A judge timeout preserves completed cases. A new run starts at case 1.
Check API logs for
`DeepEval scorer failed` and the exception class or HTTP status before
retrying. Zero completed cases can still include billable review or judge calls.

Choose 1–200 Core cases, select Run DeepEval and check both models before
accepting charges. The judge has separate costs outside the release client's
review budget. Only completed cases advance progress. The last 20 runs are
listed with timestamps, counts, models and state. Successful runs show the
five criterion-weighted means. Contextual relevancy scores the share of retrieved
statements relevant to the question and can incur extra judge calls per passage.
Older runs display N/A for missing metrics. Failure and API restart preserve progress
without retrying. Check provider usage before launching a replacement run.
The panel lists runs started by the API. Standalone CLI runs remain separate.

## MedCPT Core review

Run from backend with the retrieval extra. Use the combined Docker image
for live Core scoring. Set POLICYLENS_MODEL_DIR
if the local query, article and cross models are outside .artifacts/retrieval-models
at the repository root. No model weights are fetched by the runner.

```sh
uv run --extra retrieval python -m evals.run_deepeval --review --limit 1
```

The limit counts Core PDFs in label order. Offline mode runs PDF extraction,
policy selection, BM25 and MedCPT fusion, cross-encoder reranking and validation
with empty selections and in-process vector similarity. It emits counts and model
revisions only. It does not measure clinical quality.

Live scoring requires the release fixture digest, verified demo inputs,
OPENAI_API_KEY and separate approval for both review and judge spending.
The release budget covers review calls only. After approval, add
`--live --judge "$JUDGE_MODEL"` to the command above. A failed digest check
halts before inference. Verify fixture provenance before updating any pin.

The release generator assesses each case once through analyze_case. DeepEval
receives each criterion's masked rule, ranked evidence, validated status and
citation, and the masked reference status and citation. Alternatives share
one ranked context. Scores are averaged per criterion, not per case. Use the
existing quality report for final recommendation accuracy and safety gates.

## DeepEval chart QA

From backend, preview the 60 answerable synthetic retrieval questions offline.
The other 12 have no reference page. This benchmark is separate from the
200-case review gate and uses BM25 top four, not the production reranker.

```sh
python -m evals.run_deepeval --limit 60
export DEEPEVAL_TELEMETRY_OPT_OUT=YES
uv run --extra evaluation python -m pytest -q tests/evals/test_deepeval_runner.py
```

Set the opt-out before pytest loads plugins to avoid Sentry initialization.
Only after approving provider, credentials and cost, run one live question
with approved model IDs in JUDGE_MODEL and ANSWER_MODEL.

```sh
uv run --extra evaluation python -m evals.run_deepeval --live --judge "$JUDGE_MODEL" --generator "$ANSWER_MODEL" --limit 1
```

The OpenAI generator receives the question and ranked pages. The judge can
receive these, the answer and the gold passages used as reference text.
Each question can incur multiple charges. Results include per-question scores
and arithmetic means for faithfulness, contextual precision, contextual recall, contextual relevancy
and answer relevancy. Omitting --generator copies the first passage as a
retrieval baseline. Faithfulness then measures copied text and cannot establish
generation quality. No release threshold is applied.

The configuration digest includes the criterion assessment instructions and alternative-path instructions. Earlier reports recorded model and retrieval settings only. Compare the evaluation set and scoring version separately, and use the run ID to identify the baseline.

Use `--trace-output decisions.jsonl` to create a new file and flush a record after each case.
Choose a fresh filename for each run. The JSON report also includes `runs[].decision_traces`.
Each synthetic case records the expected and final recommendation, review flags, and
criterion results before and after validation for each alternative. A path marked
`met` may still require corroboration. Check its reason and the final review flags.
The trace excludes evidence excerpts and prompts. An interrupted request may already
have been billed even if its completed record is absent.

Run from the repository root after starting the Compose services, including the local model:

```sh
docker compose exec -T api python -m evals.run_extraction --enforce
docker compose exec -T api python -m evals.run_quality --enforce
```

The extraction check generates three portable image-only fax variants. It evaluates the fields that have ground-truth labels and lists unlabelled fields separately. For a local checkout with the optional full cohort, `--cohort-pilot` evaluates ten fax packets using the available cohort labels.

The policy evaluation runs the analysis pipeline on the 200 packaged cases. Labels are synthetic and have no clinical sign-off. The report includes policy and criterion agreement, agreement with the labelled recommendation, citation source validity, labelled citation agreement, clinical page recall at four, unsupported approvals, and elapsed case-processing P95. Citation source validity checks that each quoted passage occurs on the stated page. Gold citation agreement requires the labelled quote on the labelled page.

Each evaluation ranks passages with BM25 and combines the results with cosine similarity using reciprocal rank fusion. PostgreSQL uses pgvector for similarity. SQLite computes similarity in Python. New imports require a single BM25 run. Previously saved evaluations remain visible in history.

Use `--output PATH` to save JSON. Run `--enforce` for each release gate with the full case set. The case and packet limits are diagnostic options. Failed runtime calls appear in `errors`; attempted and evaluated counts make the test coverage visible. These reports do not contain source text, model prompts, or values from the synthetic intake covers.

## Compare runs in Operations

System administrators can select **Operations → AI Quality → Run evaluation**. Choose Core (1–200 cases) or Edge (1–50) with BM25. A smaller run uses the first cases in dataset order. Only the full Core cohort can pass the release gate. With OpenAI configured, confirm the displayed model and potential usage charges for each run. This uses the standard analysis pipeline and has no fixed spending cap. The separate paid release check has its own controls. Closing the page leaves the evaluation running. Reopen the tab to see progress. The API saves summaries automatically, including failed gates. Use the CLI below for baseline comparisons.

**Stop evaluation** finishes the current case and saves the processed subset with the requested case count. A stop before the first case leaves no history entry. Finishing the last case produces a normal complete result. Already submitted calls may incur charges.

The demo runs one API process. A background thread handles one evaluation at a time. Restarting the API interrupts unfinished work and clears live status. Check history before retrying because completed model calls can incur charges even if the run was interrupted.

With a migrated local API and provisioned local models, choose a fresh path inside the API container for each report. Save the first report, import it, and copy its run ID from **Operations → AI Quality → Run details**. Preserve reports outside the container if you plan to recreate it.

~~~sh
docker compose exec -T api python -m evals.run_quality --output /tmp/baseline.json --enforce
docker compose exec -T api python -m app.cli.import_quality --input /tmp/baseline.json
docker compose exec -T api python -m evals.run_quality --output /tmp/candidate.json --enforce
docker compose exec -T api python -m app.cli.import_quality --input /tmp/candidate.json --baseline-id "$BASELINE_ID"
~~~

Set `BASELINE_ID` to the first run ID before the last command. A failed gate still writes a report and exits nonzero. A complete run with no runtime errors can serve as a baseline even if its safety gate failed. Legacy reports without run metadata need a new evaluation. Only import reports from a trusted local runner. Import validates structure and counts but cannot establish report authenticity.

The core gate requires exactly the 200 packaged case IDs. It blocks runtime errors, unsupported approvals, invalid recommendations, criterion agreement below 80%, valid met citations below 100%, or gold citation agreement below 95%. Edge evaluations have no release gate. Comparison requires a complete cohort, model information, no runtime errors, matching label and PDF hashes, the same scoring version, trial count, search mode and search backend. Keep the scoring version in sync with changes to scoring rules. The configuration digest covers generation and embedding model choices and the reranker. The reported models come from generation events.

An increase in false holds or decrease in approval recall produces a warning independent of the gate. False holds count approval-labelled cases sent to manual or pending review. Approval recall divides correctly recommended approvals by all approval-labelled cases. A zero denominator yields no rate. For investigation, compare each criterion's `retrieved_at_four` flag with its model and validated results and the final review flags. A retrieval hit alone does not establish a cause.

P95 latency increases above 20% and estimated cost increases above 15% also produce warnings when their baselines are positive. Costs require complete generation estimates and matching price settings. Missing values yield no delta. These are single-trial observations, so repeat evaluations before attributing changes to a model or prompt.

## Evaluate reviewed feedback separately

Use the same migrated local database that records the physician's review. Only approved synthetic examples from `dataset/synthetic_policies/evaluation/feedback_cases.json` participate. The runner stops before inference if there are none. Keep generation on local Ollama and provide a fresh output path for each run.

~~~sh
docker compose exec -T -e POLICYLENS_GENERATION_PROVIDER=ollama api python -m evals.run_quality --feedback --output /tmp/feedback-v1.json
docker compose exec -T api python -m app.cli.import_quality --input /tmp/feedback-v1.json
~~~

Run the candidate against the same approved set and import its new report with `--baseline-id "$BASELINE_ID"` using the earlier feedback run's ID. Import rechecks approvals, case IDs, labels, PDFs and the policy version digest. If the approved inputs changed, run a new baseline and candidate. Do not edit a saved report to make it match.

Feedback has no release gate. Check the evaluated count, errors and unsupported approvals in AI Quality. The fixed 200-case denominator stays unchanged. The CLI rejects `--feedback` with `--edge`, `--enforce`, a case limit or a custom dataset directory.
