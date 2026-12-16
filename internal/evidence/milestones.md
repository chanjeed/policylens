# PolicyLens implementation and verification record

Mark a milestone complete after documenting observed results and evidence. For changes that pass testing, record the commit and push result. See the local `AI-Powered_Prior_Authorization_Copilot.pdf` for the original assignment.

| ID | Deliverable | Manual check | Status |
| --- | --- | --- | --- |
| 01 | Requirements matrix and synthetic data | Check policy and evaluation counts and cited sources | Passed locally |
| 02 | Startup and environment | Verify UI, API, DB, worker and model connectivity in Compose | Compose and both model checks passed |
| 03 | Portal JSON intake | Inspect case ID and intake fields after submission | PostgreSQL integration passed |
| 04 | Fax intake and OCR | Submit an image PDF and verify page numbers and OCR output | Live fax intake path and Tesseract passed |
| 05 | Deduplication | One request yields one case, two submissions and the original receipt time | PostgreSQL integration passed |
| 06 | Deadlines and priority queue | Verify expedited 72 hours, standard seven calendar days and time-remaining order | Core passed |
| 07 | Missing and supplementary documents | Check draft, same-case submission and document version update | Chromium, PostgreSQL, core and API passed |
| 08 | Case and role authorization | Check access and audit for four user types | API regression passed |
| 09 | PHI masking | Check that identifiers stay out of models, embeddings and logs | Synthetic fixtures passed |
| 10 | Search across at least ten policies | Filter by policy version, code, type and line of business | 20 policies and real embeddings passed |
| 11 | Evidence-based criteria assessments | Check satisfied, missing, conflicting and alternative evidence and citations | Four live 7B cases and citations passed |
| 12 | Case details | Check deadline, evidence, original and history | Chromium and live worker passed |
| 13 | Copilot | Ask about lumbar MRI gaps and expedited case risk | Live analysis, both questions and deadline boundary passed |
| 14 | Final decision and audit | Check physician decision, second review and self-signature restrictions | PostgreSQL, dual review and auditing passed |
| 15 | Six negative tests | Check finalization, originals, sessions, document instructions and audit | Six rejections and audit passed |
| 16 | Assigned seed fixes | Investigate, fix and verify independently | Awaiting distribution |
| 17 | AI quality | Evaluate 200 synthetic cases and extraction fixtures | 200 synthetic cases and OCR passed, clinical validity unverified |
| 18 | Retrieval comparison | Compare PostgreSQL and BM25 under identical conditions | Both passed 200 cases and concurrent intake comparison |
| 19 | Functional CI | Verify failures block staging promotion | Passed locally, hosted CI deferred |
| 20 | Security CI | Verify failures block staging promotion | [Two configurations passed locally](m20-security.md), hosted CI deferred |
| 21 | Clinical safety and AI quality CI | Verify failures block staging promotion | Passed locally, hosted CI deferred |
| 22 | All gates pass | Check promotion of the same artifact and staging smoke tests | [Passed locally](m22-local.json), hosted CI and promotion deferred |
| 23 | Outage detection | Check intake, deadlines and backlog during OCR outage | Local live worker and PostgreSQL passed, recovery in M24 |
| 24 | Recovery | Reprocess affected cases by deadline and recheck | Live worker recovery and rechecks passed |
| 25 | Load test | Measure stage P95, waits and usage | Small pipeline passed, production scale unverified |
| 26 | README | Reproduce startup, tests and data preparation in a fresh environment | Passed with fresh DB and cached models |
| 27 | Production design and release | Review ADRs, scope matrix, residual risks and exceptions | Design cross-check passed, production release blocked |
| 28 | Evidence and demo | Walk through both questions and a human decision, reconcile all requirements | [Local demo passed](m28-walkthrough.md), M16 and hosted CI evidence missing |
| 29 | AI and system monitoring | Check stage latency, errors, sensitive data exclusion and continuity during monitoring outages | Proposed, unimplemented |

## 29 AI and system monitoring proposal

When review slows, distinguish queue delay, OCR, retrieval and model response time. Arize Phoenix is the leading candidate because it supports local evaluation. Compare LangSmith on storage location, cost and operational overhead before deciding. Keep physician decisions and actions in the existing audit log.

1. **Define the measurement scope.** Test an optional synthetic-only Compose profile. Specify permitted fields such as stage, duration, outcome, counts and token usage in advance. Exclude patient identifiers, case IDs, document text, prompts and model response text.
2. **Trace individual operations.** Propagate anonymous OpenTelemetry trace IDs from API intake through DB jobs to the worker. Inspect the order and duration of OCR, embedding, retrieval, generation and citation validation in Phoenix.
3. **Monitor trends.** Collect aggregate metrics with Prometheus and display stage P95, error rates, queued counts and token usage in Grafana. Keep trace IDs out of metric labels.
4. **Test synthetic submissions.** After M02 model connectivity checks, compare normal and failed OCR. Phoenix must identify delays and failures, and Grafana must show backlog changes. Verify that exports exclude test identifiers and document text and that intake, analysis and auditing continue when monitoring stops.

When repeating M23–M25 outage, recovery and load tests, retain conditions, screenshots, leakage checks and shutdown test results. Demonstrate how to locate a delayed stage in M28.

## 23 Detection and impact during an OCR outage

On 2026-12-12, we migrated an empty temporary PostgreSQL 16 database and ran FastAPI and a separate worker. The isolated environment had Poppler but lacked Tesseract. Existing services stayed running.

1. Generate distinct synthetic faxes with `python scripts/prepare_demo.py --variant E --output .artifacts/demo` and `python scripts/prepare_demo.py --variant B --output .artifacts/outage-B`. Reusing the same PDF under another submission number returns 409. E had no text layer. Both pages rendered successfully.
2. As the demo provider, submit E as standard and start `python -m app.worker`. Once the audit log shows `analysis / retry_scheduled`, submit B as expedited with another submission number. Intake succeeded for both, using the specified priorities.
3. Use the query below to check the backlog for the latest document versions. Both jobs reached `failed / analysis_unavailable` after four attempts, with case status `needs_review`. The worker stayed up. The list API returned expedited before standard. Both receipt times and deadlines (72 and 168 hours) matched the initial responses.

```sql
SELECT c.id, c.status, c.received_at, c.deadline_at,
       j.status AS job_status, j.attempts, j.error_code
FROM cases c JOIN jobs j ON c.id = j.case_id AND c.document_version = j.document_version
WHERE j.status IN ('queued', 'running', 'failed')
ORDER BY c.deadline_at;
```

Detection relied on manual audit and database checks. The error code alone cannot distinguish OCR and model outages.

We separately [tracked two cases](m23-ocr-outage.json) in M22's dedicated `m20b2` environment. To reproduce, use a synthetic database without unfinished jobs and stop the resident worker before running `docker compose exec -T api python - --confirm-isolated-project < ops/check_ocr_outage.py`. The short-lived worker's PATH exposes only Poppler. Submit two-page image faxes in standard then expedited order. After the standard job's first failure, the expedited request also received 202. Auditing showed three scheduled retries and one failure per case. Both retained document version 1, original receipt times and 168-hour and 72-hour deadlines. M24 uses the same cases for recovery.

## 02 Compose startup and connectivity

`bash ops/check_stack.sh` checked the UI, API, database, resubmission and worker connectivity to pgvector 0.8.2, all-minilm (384 dimensions) and qwen2.5:7b (structured output). Four jobs completed and 22 in-container regression tests passed. A startup retry resolved the first disconnection. Checks passed again after a UI restart. The probe used 1,024 tokens and batch size 32. Normal review at 8,192 tokens exhausted memory with 7.75 GiB allocated to Docker, so full case evaluation moved to M10 onward.

## 04 Fax images and page mapping

Submitting synthetic image PDF E to the Compose API returned 202. The stored PostgreSQL bytes matched. Tesseract 5.5.0 found expedited priority on page 1 and MRI text on page 2. Mean word confidence was 0.910 and 0.961 respectively. `docker compose exec -T api python -m evals.run_extraction --enforce` matched all 18 fields across A, B and E, covering patient ID, provider ID, service code, diagnosis code, service date and priority. Scoring covered only synthetic cover sheets. Clinical findings were unscored.

## 10 Policy filtering and search

`docker compose exec -T api python - < scripts/check_policy_search.py` checked 20 policies. Plan, service code, type and effective date selected a unique match. All 80 variants with one condition mismatched yielded no candidates. PostgreSQL full-text search, pgvector and all-minilm retrieved the correct page in the top four for all 60 criterion queries. Each policy had one version. The check excluded competing versions and clinical document retrieval comparisons.

## 11 Evidence-based assessment with a live model

`docker compose exec -T api python - < scripts/check_review.py` evaluated synthetic lumbar MRI cases A (met), E (missing attachment), H (contradiction) and D (alternative pathway). With qwen2.5:7b (8,192 tokens), all-minilm and PostgreSQL, results matched 12/12 criteria, 11/11 expected citations and 4/4 recommendations. Durations were 37.3, 44.7, 47.0 and 36.7 seconds respectively. Citations come from source paragraphs. Unresolved contradictions require review. Versioned metadata distinguishes alternative pathways. An unmet finding requires negative evidence for every pathway. All 25 regression tests passed. M17 covers quality across 200 cases.

## 12 Live case details check

`node frontend/tests/live-review.mjs` submitted synthetic E to the API. The 7B worker stored met, met and unknown in order. Chromium checks covered the deadline, six-week record and page 1 citation, masked PDF, physician access to the original and analysis completion history. The original matched the submission byte for byte. For another port, set `POLICYLENS_UI_URL` to the local URL.

## 13 Case Copilot

`node frontend/tests/live-review.mjs` identified a conservative treatment summary as missing from live analysis, checked the expedited 24-hour risk query and verified both recorded intents. Separately, we advanced only the API clock to 49 hours after receipt for the M12 case. Initially excluded, the case qualified with 23 hours left and produced the same follow-up answer. The API composes answers from stored live model assessments and database records.

## 14 High-cost signature and finalization

A dedicated Compose project used a synthetic request with an estimate of 12,000 and a threshold of 10,000. A reasoned decision triggered second review. The same physician's repeat signature returned 409. Another physician finalized the case. The audit API showed three events in order, including both physicians and the rejection. Fourteen core and API regression tests passed.

## 15 Access restrictions and audit evidence

`docker compose exec -T api python -m pytest -q tests/api/test_api.py tests/privacy/test_privacy.py` passed ten tests. Other providers' cases were hidden. Intake access to originals and nurse denials were rejected. Revoked sessions returned 401 and unauthorized identifier display returned 403. Each rejection increased the corresponding audit count.

`docker compose exec -T api python - < scripts/check_document_boundary.py` processed an approval instruction in a synthetic PDF. Checks confirmed a live worker model call, document_instruction rejection, referral for review and no final decision. Text detection has limitations. API and database transaction controls independently check final decision authority.

## 17 Quality gate for 200 synthetic cases

Scoring used the same measure / passes_gate logic as `docker compose exec -T api python -m evals.run_quality --search-mode fts --enforce`, with 7B (845dbda0ea48), all-minilm (1b226e2802db) and PostgreSQL. The first run failed with 466/600 criteria, nine false approval recommendations and one error. Checks for separate clinical episodes and negation routed weak recommendations to human review. The second run failed with 497/600, zero false approval recommendations and one timeout. Only local inference timeouts receive one retry. Every attempt is audited.

The [final measurements](m17-fts.json) covered all 200 cases, 499/600 criteria, 540/559 citations, 326/326 supporting references for met criteria, zero false approval recommendations, zero errors and case P95 of 42.36 seconds. [OCR](m17-ocr.json) scored 18/18. All 159 review cases went to review. Of 41 approval labels, only 13 received approval recommendations and 28 went to review. Deferrals remained frequent despite passing thresholds including 80% criteria agreement and 95% citation accuracy. Tuning and reevaluation used the same synthetic cohort. Unseen cases, clinical accuracy and production performance remain unverified.

## 18 Retrieval comparison

[PostgreSQL full-text search](m17-fts.json) and [in-app BM25](m18-bm25.json) used the same pgvector, embeddings, rank fusion and 200 synthetic cases. Both passed quality gates with clinical document Recall@4 of 559/559 and zero false approval recommendations. Criteria agreement was 499/600 and 501/600, citations 540/559 and 543/559, recommendation agreement 172/200 and 173/200, and case P95 42.36 and 36.34 seconds respectively.

`docker compose exec -T api python - < scripts/compare_search_load.py` alternated execution order by policy and ran one synthetic intake and one list query alongside each search. All 40 API calls per approach succeeded, with 60/60 policy criteria pages for both. Search P95 including embedding was 0.768 and 0.608 seconds from 20 samples each. BM25 also used SQL for vector computation. These small single-machine samples excluded OpenSearch, index switching and load isolation. BM25 remains a candidate for further testing. Production selection is pending.

## 19 Local functional gate

In a rebuilt dedicated Compose environment, the synthetic control `FAILED_GATE=functional bash ops/check_release.sh functional` returned BLOCK with exit code 1. With `FAILED_GATE=none`, the same gate returned PASS with exit code 0. Checks covered 20 policies, 200 cases, UI and API connectivity, resubmission, 14 functional tests and Chromium intake, supplementation and permissions. The user deferred GitHub Actions runs and promotion evidence for M19–22.

## 21 Local clinical safety gate

On the M20-tested `m20b2` images from `6638537`, `FAILED_GATE=clinical bash ops/check_release.sh clinical` returned BLOCK and exit code 1 after full evaluation. With `FAILED_GATE=none` the same gate returned PASS and exit code 0. [Both runs](m21-clinical.json) covered nine review tests, OCR 18/18 and 200 synthetic cases with 499/600 criteria, 540/559 correct citations and zero false approval recommendations, invalid recommendations or errors. These results exclude hosted CI and later builds.

Runs completing only 199 and 198 cases and a run interrupted by Docker disconnection all failed. Before retrying, we verified that another environment's model was no longer resident. Thresholds stayed unchanged. To prevent stale results, move previous evidence to a separate directory and capture the current JSON from evaluation stdout. A simulated connection failure confirmed that prior pass indicators and evaluation files did not carry forward.

## 22 Three local gates and image identity

We used tracked files from `6638537`, images from `m20b2` and gate scripts from `12b0cd8`. For each of `functional`, `security` and `clinical`, we ran `bash ops/check_release.sh` with the gate name, setting `FAILED_GATE` to that name and then to `none`. An empty Trivy DB caused a failure. Security checks ran again after refreshing the DB. We compared each run's `exit-code.txt` and `control.txt`. Among [combinations of six runs](m22-local.json), the three combinations with a failure skipped startup checks.

Only when all exit codes were zero did we run `docker compose up --no-build --pull never -d api worker frontend`. Image IDs matched the tested images for all three running services, and `python3 ops/smoke.py --frontend --intake` passed. GitHub Actions job dependencies, staging transfer and independently developed concurrent builds remain unverified.

## 24 Post-incident recovery record

The [OCR recovery record](m24-ocr-recovery.json) follows the same two M23 cases. After verifying Tesseract 5.5.0 was available again, we checked target IDs, synthetic submission numbers, document versions and failure states and ran `docker compose exec -T api python -m app.worker --retry-failed <standard-ID> <expedited-ID>`. Both jobs entered the queue before `docker compose start worker`. The expedited case finished first, then the standard case, completing both in 120.645 seconds from requeue with zero failed jobs. Receipt times, deadlines and document versions stayed unchanged. Auditing captured failure, requeue and completion per case. Twelve post-recovery UI, resubmission, permission and privacy tests and the clinical safety gate passed (nine tests, OCR 18/18, 200 completions and zero false approval recommendations). Timing excludes detection-to-requeue delay and release rollback.

In a dedicated environment, we requeued only the latest document version of a synthetic fax that had failed from memory exhaustion and verified completion. Then `python3 ops/drill.py --confirm-isolated-project --timeout 600` stopped the sole worker. Analysis of two new synthetic cases was delayed. Both jobs were queued in the DB while intake and deadlines continued. After restart, expedited then standard completed in 55.537 seconds from shutdown with zero failed jobs. The [record](m24-recovery.json) contains synthetic IDs. No version rollback took place.

Post-recovery UI, intake, resubmission and deadline smoke tests passed, as did 12 permission and PHI tests and the clinical safety gate (nine tests, OCR 18/18, 200 live model cases, 499/600 criteria, 540/559 citations). Prevention requires preflight memory checks and monitoring the oldest queue wait. Detection was manual. Production-scale recovery time remains unverified.

## 25 Single-worker measurements

For the [additional measurements](m25-timed.json), we stopped the resident worker on an empty synthetic-only queue and ran `docker compose exec -T api python - --timed-worker --confirm-isolated-project --requests 20 < scripts/check_pipeline_load.py`. The measurement process ran one worker and recorded when actual PDF reading, OCR and field extraction functions finished. Requests contained two image pages. One warm-up was excluded. P95 was the 19th ordered value in each group of 20. No retries or failures occurred. Restart the resident worker afterward if needed.

| Concurrency | Wait | PDF reading and OCR | Intake to extraction | Intake to completed analysis | Chat |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.929 s | 3.536 s | 4.459 s | 47.568 s | 0.009 s |
| 2 | 47.393 s | 3.705 s | 50.852 s | 95.272 s | 0.010 s |

Waiting increased at concurrency two. Each column is aggregated independently. Do not add P95 values. Chat uses stored analysis. Against another DB, `ops/load.py` completed all attachment-free submissions in groups of 12 (concurrency two) and 24 (concurrency eight), with intake P95 of 0.015 and 0.060 seconds. These measurements exclude production load and 200-page documents.

### Initial reference measurements

`docker compose exec -T api python - < scripts/check_pipeline_load.py` measured synthetic submissions with a one-page image PDF, two sequentially and two concurrently. [Reported P95](m25-load.json) was the maximum of each pair. Intake to completed analysis took 38.418 and 28.743 seconds, waiting 0.658 and 14.162 seconds, intake to first model call 2.207 and 15.670 seconds, and chat on saved results 0.008 and 0.003 seconds respectively. Each group reported 7,080 input and 334 generated tokens. First-call timing was estimated from model audit timestamps and duration and includes intake, waiting and extraction. Different warm-up states prevent conclusions about parallelism. Do not extrapolate to 200 pages, 800 users or 20,000 daily requests.

## 26 Reproducing startup

We unpacked tracked files from `087e985` into a separate directory. An incomplete pnpm cache blocked offline builds, so the standard README build produced the API and frontend. We used an empty database (zero cases or policies, `0008_content_match`), a dedicated verification subnet and existing read-only models. Checks confirmed pgvector 0.8.2, 384 dimensions, 7B connectivity, publication of 20 policies, consistency of 200 synthetic cases and generation of fax, JSON and reference data. M20 VEX was not applied to this build.

pytest passed 113 tests and skipped one requiring an optional Medicare PDF. After mounting local materials read-only, both `tests/integrations/test_cms.py` tests passed. Starlette emitted a deprecation warning. Type checks and Chromium intake, supplementary submission and permissions passed. Submitting a synthetic fax and portal JSON from the same provider through the API confirmed resubmission uniqueness, duplicate candidates after extraction, intake staff merging and preservation of first receipt and expedited deadline.

### Initial verification

We unpacked tracked files from fcfd0da into a separate directory and used a dedicated Compose project and fresh database. Models shared an existing read-only cache. Fresh downloads were untested. A resident 7B model in another environment initially left insufficient memory. We unloaded that model and retried.

[README](../../README.md) startup checks covered the UI, API, resubmission, deadlines, pgvector, 384-dimensional embeddings and 7B responses. pytest passed 28 tests with one warning. Checks confirmed consistency of 20 policy versions and 200 evaluation cases plus generation and retrieval of image PDFs, JSON and OCR ground truth.

## 27 Release documentation review

We compared pages 3, 5 and 6 of the assignment PDF with [design and ADRs](../design/architecture.md), [scope, exceptions, risks and measurements](../readiness.md) and [promotion procedures](../engineering/release-evidence.md). We distinguished local fault injection from actual scan results. For both tested M20 configurations, normal runs exited 0 and injected failure runs exited 1. Release remains blocked pending M16 independent verification and hosted CI evidence of blocking and promotion.

The risk update separates M21–M25 `m20b2` from M26 `087e985`. [New build scan results](m27-scope.json) had 81 API and nine frontend rows covering 37 distinct findings still awaiting VEX review. CVEs, packages and severities matched the older version, but configuration and execution paths require reassessment. Differences between the dedicated network and standard Compose settings interrupted DB and UI connectivity during verification. After restoring the original configuration, 20 separate permission and privacy tests passed. Documentation review passed. The new build remains blocked.

## 01 Synthetic data verification

- `python3 -B scripts/verify_fixtures.py` verified 20 policy versions and 200 cases.
- In the full-data workspace, `python3 -B dataset/verify_cohort.py` confirmed referential integrity across 300 faxes, 5,000 submissions, 4,750 cases and 20,000 historical records.

## 05–07 Persistence and deadlines

- To reproduce M07, start the synthetic UI and API and run `node frontend/tests/browser-smoke.mjs` from the repository root. In Chromium, an intake specialist checked the draft request for missing documents and submitted one synthetic PDF through Documents. The UI displayed the file, the attachment disappeared from the API's missing items and the version advanced by one. Case ID, first receipt and deadline stayed unchanged. Fourteen core and API regression tests also passed. M11 covers AI reassessment after supplementation.

- Seven tests in `backend/tests/services/cases/test_core.py` passed, covering duplicates, deadline priority, lease takeover, stale result invalidation after supplementation, second review, corrections and targeted reprocessing.
- We applied Alembic to a temporary database using cached PostgreSQL 16 and pgvector. Fax and JSON intake over HTTP yielded one case, two submissions and a 72-hour expedited deadline. This check covered fax storage. Tesseract recognition accuracy was tested separately.

## 09 Masking and evidence regression

- Six tests in `backend/tests/services/analysis/test_analysis.py` and `backend/tests/privacy/test_privacy.py` passed. Synthetic data and a recording test transport verified versioned PDF analysis, rejection of unauthorized citations and model and embedding boundaries.
- Live processing with Tesseract and local models, accuracy across all 200 cases and clinician evaluation require separate checks.

## 03, 08 and 13–15 Intake and review APIs

- `backend/tests/api/test_api.py` covered intake, scope and audit regression including authentication revocation, access beyond privileges, nurse denial, intake document scope and identifier authorization.
- API checks using saved synthetic analysis verified criteria and deadline conversations, in-case follow-ups and physician decisions. End-to-end checks starting with OCR and inference awaited a runtime environment.

## 02 and 12 Workbench browser checks

- The Next.js production build and TypeScript type checks passed.
- Chromium and a real PostgreSQL instance verified login, JSON intake, expedited queue and details, nurse visibility, physician identifier display, denial of access to another provider and clearing of the previous case from the screen.
- Compose configuration validation passed. Combined container execution and display of OCR and model evidence remained unverified at this stage.
- `scripts/smoke_postgres.py` ran against real PostgreSQL and verified ranking contracts for full-text search, pgvector and BM25 with fixed test vectors. Quality and performance comparisons awaited a model runtime.

## 17–22 and 25 Release validation

- Twenty-two backend core, HTTP, privacy, analysis and scoring regression tests passed with cached dependencies.
- CI YAML, Compose and Bash syntax checks passed. Twelve local combinations of gates and fault selection failed only the selected gate. Hosted CI promotion and blocking records were unavailable.
- Local Uvicorn and temporary PostgreSQL processed attachment-free portal submissions. All 12 requests at concurrency two succeeded with intake P95 of 0.139 seconds. All 24 at concurrency eight succeeded with intake P95 of 0.036 seconds. Each was a single small run. OCR, analysis and chat P95 and production scale remained unverified.
