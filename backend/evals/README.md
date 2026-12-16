# Synthetic evaluation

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
