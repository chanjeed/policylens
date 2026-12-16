# Evidence retrieval and AI design

[Retrieval-augmented generation in PolicyLens and how to verify it](#retrieval-augmented-generation-in-policylens-and-how-to-verify-it) · [Synthetic patient history](#synthetic-patient-history) · [Clinical evidence retrieval • 2026-12-13](#clinical-evidence-retrieval--2026-12-13) · [Proposed multi-agent design for PolicyLens](#proposed-multi-agent-design-for-policylens)

## Retrieval-augmented generation in PolicyLens and how to verify it

After intake, the worker retrieves applicable policies and clinical documents. AI uses that evidence to suggest a result for each review criterion. This process is called retrieval-augmented generation (RAG). **A qualified reviewer signs the decision.** [Nurse approval conditions](../adr/0009-nurse-approval.md) restrict which cases can be signed without a physician.

- [Managing the policy library](#managing-the-policy-library)
- [Checking saved results](#checking-saved-results)
- [Testing a new request](#testing-a-new-request)
- [How retrieval and assessment work](#how-retrieval-and-assessment-work)
- [Testing retrieval and assessment separately](#testing-retrieval-and-assessment-separately)

### Managing the policy library

Select the **System Admin** demo account to open **Policy library**. Administrators manage shared policies and cannot access individual requests or clinical documents. Upload only synthetic or public policy PDFs. Anyone can switch demo accounts, so use this environment only for local testing.

1. In **Upload policy**, select a source and PDF. The limits are 40 MiB and 200 pages. For public, CMS and long documents, the worker extracts text from every page and runs OCR only where needed. It processes the first 26,000 characters per page.
2. Filter **Source excerpts** by category or keyword. Use **View page** to locate the passage in the extracted text and **Open PDF** to check the original page. Select **Add** for each candidate you want to keep. Verify prerequisites, exclusions, alternatives, required documents, page references and effective dates. Enter omissions manually. **Save draft** keeps only the criteria you selected or edited. The original and extracted text remain available.
3. Use **Test search** to check results for that version. Search normally combines keywords and vectors. The screen indicates keyword-only search when the model is unavailable or a document exceeds 320 chunks. Testing does not apply the policy to cases.
4. Verify the source and conditions, check the box and select **Publish**. Published content is immutable. For revisions, register a new version under the same plan and policy IDs and specify the effective date. **Retire** removes a version from search. After reviewing an older version, use **Restore** to reinstate it. See **History** for the action log.

Pages with many tables or symbols can exceed the embedding model's input limit even with few characters. If Ollama reports an input length error, the worker splits masked passages into shorter pieces, resubmits them in batches and averages the vectors for each passage. Results preserve the original passage text and page number.

For each plan and policy ID, the system selects the latest published version effective on or before the intake date. It rejects duplicate publications with the same effective date. Publication affects subsequent analyses and leaves saved results intact. Multiple distinct candidate policies require human review.

#### Candidate extraction and human review

The worker scans every page of public and CMS documents and synthetic documents exceeding 20 pages or 14,000 characters. Short synthetic documents use the existing structured extraction process. The worker extracts original text around headings and condition terms and removes duplicates and masked passages. Ollama only classifies excerpts. **Coverage** identifies eligibility conditions, **Limitation** restrictions and exceptions, **Documentation** required records and **Context** surrounding information. All candidates require human review.

The worker classifies up to 20 batches of at most 64 candidates and 11,500 total text characters each. Failed or excess candidates remain **Unclassified**. The page count scanned does not guarantee complete extraction. Check the original for tables, images, long pages, conditions spanning pages and boundaries between revision history and policy text.

There is no fixed cap on the total number of verified criteria. Case analysis processes up to 12 criteria and 24 paths per call, then combines the results. Each criterion supports up to five alternatives. Unreviewed candidates prevent direct publication.

#### Initial setup and CMS documents

Normal migrations preserve existing versions and review results. New databases start empty. To test PDF extraction, use **Upload policy** without seeding reference answers. Compare suggested document names with criterion quotations on the same page. If a name is missing, the administrator checks the original and fills it in. The Provider sees blank fields as unverified.

Only to reproduce predefined test scenarios, run `docker compose run --rm --no-deps migrate python -m app.cli.policy_seed --fixtures` after migration in an isolated evaluation database. This publishes 20 synthetic policies and registers up to 10 recognized local CMS originals from `dataset/lcd_pdf/` as drafts. Repeated runs preserve existing versions.

The initial CMS drafts cover selected conditions for demonstration only. The lumbar MRI example uses plan `MEDICARE`, policy `L34220`, version `40`, effective date 2025-10-23 and demo service code `LCD-L34220`. CMS and public policy cases always require human review, even after publication. Evaluation commands remain pinned to the original synthetic policies, independent of administrative edits.

#### Search indexes for published versions

After publication and migration, the [worker](../../backend/app/services/policies/index.py) detects pending versions and saves passages with page numbers and embeddings to PostgreSQL's `policy_chunks`. It commits the entire version atomically, keyed by version ID, an identifier derived from the model name and chunking method, and sequence number. Use a different tag when changing models. Replacing weights under the same tag cannot be detected automatically.

On the details screen, confirm **Search index ready for this version** and run **Test search**. **Hybrid · saved index** combines full-text search and cosine similarity over stored passages and vectors. Case review restricts search to specified pages of the selected version and reuses the query vector computed for clinical document search. Patient document vectors are never persisted.

While indexing is in progress, cases use on-demand search. Embedding failures retry after one minute. After a worker crash, processing resumes when the 15-minute lease expires. Retired versions are excluded from new cases. Restoring the same version reuses its completed index. Administrators can still search by keyword during model outages. If clinical assessment fails, human review is required.

### Checking saved results

Nurses and physicians can select **View policy** in **Policy & evidence** to open the policy PDF used for analysis. Each **Policy p.** link opens the supporting page. The historical version remains visible after publication of a newer version or retirement of the old one. If the applicable version cannot be identified, the link is hidden.

Use only local synthetic data. Never use real patient information. See [local startup instructions](../../README.md#run-locally) if needed.

1. Open the [review workspace](http://localhost:3000). If you changed the port, use the startup configuration, for example [33127](http://127.0.0.1:33127).
2. As **Nurse**, open an analyzed case and verify completion in **History**.
3. In **Policy & evidence**, review the policy ID, version and each criterion result. Open a citation such as **Evidence · p. 1**. Check that the passage appears on that page and supports the result.

These steps verify saved results. For API verification, use the [Python example in the API guide](../engineering/api-endpoints.md#getting-started). Compare `policy` and each criterion's `status` and `citation` (document ID, page and text) from `GET /api/cases/{case_id}/criteria` against the screen.

### Testing a new request

This test covers intake through worker processing. It generates demo files and submits a request. The demo uses a fixed reference number, so a duplicate submission may link to an existing case. Use the separate tests below to check reanalysis.

1. From the repository root, run the following in an environment with the backend dependencies installed.

   ~~~sh
   python scripts/prepare_demo.py --variant E
   ~~~

2. As **Intake** or **Provider**, select **New intake → Portal JSON**. Choose `.artifacts/demo/portal.json` and select **Submit request**. The reference is `POLICYLENS-DEMO-MRI`. This example requires no fax.
3. Switch to **Nurse** and open the same case. Analysis runs asynchronously. Reopen the case after completion and compare it with the expected results below.

#### Expected lumbar MRI results

In the [reference labels](../../dataset/synthetic_policies/evaluation/labelled_cases.json), `CASE-SYN-001-E` uses policy `SYN-001` version 1. The examples below refer to the PDF attached to the Portal JSON request.

| Criterion | Expected result | Evidence to check |
|---|---|---|
| SYN-001-C1 | `met` | Page 1 says “Requested service: Lumbar MRI.” |
| SYN-001-C2 | `met` | Page 1 documents “six completed weeks” of conservative care |
| SYN-001-C3 | `unclear` | The conservative care summary is missing. The reference citation is `null` |

The record states the duration of treatment, but the required summary is missing. Expect `pend_for_review`. Missing documentation alone does not establish `not_met` (explicit noncompliance).

In **Copilot** in the header, ask `What is missing for this lumbar MRI?` and check for `conservative care summary`. For Ollama, run `env -u OPENAI_API_KEY make start` and press Enter at the prompt. The [synthetic demo configuration](../engineering/openai-demo.md) uses the OpenAI Responses API. On the case details screen, the model selects a read-only operation based on the question. Evidence searches select citations from masked documents used in the current analysis and the corresponding policy version. The worker does not reanalyze the request.

On the case list, ask `Which cases have 6d left before deadline`. The model specifies filters and the API uses the same remaining-day calculation as the screen. Follow up with `Only MRI cases` and `How many?` to reuse signed filters and the reference time. Each query fetches fresh database results. `within 6 days` covers the next six days and excludes overdue cases.

On the policy list, policy details and Operations screens, the model prepares screen-specific filters. The API verifies view permissions and queries the database. The model selects rows for the answer. The API formats the original values and wording and derives links from database records. For example, on the case list ask `Which cases are overdue?`, then narrow the results with `Of those, only the expedited ones please`.

Follow-ups on the same screen reuse the previous filters. Case details reuse the previous question. Switching screens or accounts resets the displayed conversation. Audit records omit question and answer text. When the model is unavailable or output validation fails, the system asks the user to retry or check the filters without guessing intent locally. Authorization errors produce no answer.

### How retrieval and assessment work

1. **Read the documents.** The [worker](../../backend/app/worker.py) processes intake jobs, extracts embedded PDF text and uses [Tesseract OCR](../../backend/app/libs/ocr.py) for image pages. It masks identifiers and splits text into short passages retaining document IDs and page numbers.
2. **Select the applicable policy.** Filter [published versions](../../backend/app/services/policies/library.py) by plan, effective date at intake, service code and any specified service type, policy ID or version. If the selection does not yield exactly one candidate, route the case for human review.
3. **Search by criterion.** Build the query from the policy name, criterion text and required document names. The [search service](../../backend/app/services/policies/search.py) ranks request materials and policy text separately. It selects up to four passages from the request and two from the criterion's specified policy pages and supplemental pages.
4. **Assess the evidence.** In local mode, the [analysis workflow](../../backend/app/workflows/case_analysis.py) sends the criterion and numbered evidence candidates to Ollama's `qwen2.5:7b` and receives a structured result and source IDs. For alternatives (`any_of`), it sends individual rules and combines the results. It validates citations against candidates and returns `unclear` for unverifiable evidence or unresolved conflicts.
5. **Save the results.** The [worker](../../backend/app/workers/case_analysis.py) saves document versions and recommendations. The [reviewer's signature](../../backend/app/workflows/case_decision.py) records the final decision. Reviewers can open citations and verify the content.

For each alternative, the system checks counts and durations against citations in the relevant units. An initial visit and follow-up count as two visits. Eight weeks satisfy a six-week minimum. Insufficient duration or planned treatment alone cannot support an approval recommendation. A single meaningful word shared by the citation and criterion can pass the lexical check. Negation, contradiction and source validation still apply. The AI recommendation is stored separately from the final decision.

#### Why combine keyword and semantic search?

Keyword search finds distinctive terms such as “MRI.” Semantic similarity can also retrieve passages that describe the same treatment in different words.

| Mode | Keyword search | Semantic search in Compose |
|---|---|---|
| `fts` | PostgreSQL English full-text search and `ts_rank` | `all-minilm` embeddings with cosine similarity in pgvector |
| `bm25` | Python BM25 accounts for term frequency, rarity and document length | Same as `fts` |

Both modes combine keyword and semantic rankings using reciprocal rank fusion (RRF). Each search adds `1 / (60 + rank)` for candidates with a positive score. Passages ranked highly by both are more likely to be selected. A high rank alone cannot establish that a criterion is met.

### Testing retrieval and assessment separately

From the repository root, use the same Compose project and environment variables as at startup. Do not regenerate an existing database password. Check service status and installed models with the following commands.

~~~sh
docker compose ps
docker compose exec -T ollama ollama list
~~~

#### 1. Test policy retrieval alone

~~~sh
docker compose exec -T api python - < scripts/check_policy_search.py
~~~

The [search test](../../scripts/check_policy_search.py) uses PostgreSQL and the actual embedding model. It checks that unrelated plans and requests predating a policy are excluded and that results include the target pages for each criterion. `top-four hits` counts searches with the correct page in the top four. Passing does not require every search to score a top-four hit.

#### 2. Test assessments and citations

~~~sh
docker compose exec -T api python - < scripts/check_review.py
~~~

The [review test](../../scripts/check_review.py) directly analyzes lumbar MRI cases A, E, H and D. Each row reports criterion agreement, reference citation agreement, processing time and errors. Check for exit code 0. On failure, compare each case ID with the reference labels. Use a new request in the UI to verify intake and queue behavior.

#### 3. Compare search methods

~~~sh
docker compose exec -T api python -m evals.run_quality --search-mode both --case-limit 1
~~~

The [evaluation tool](../../backend/evals/run_quality.py) analyzes the same case with both methods as a smoke test. Remove `--case-limit 1` for a full comparison. Repeated calls use a real model, so avoid concurrent evaluations or load tests. Compare criterion and citation agreement. Processing time includes model inference.

#### Troubleshooting

| Symptom | What to check |
|---|---|
| Case remains pending analysis | Run `docker compose ps` to check worker and ollama. Look for `all-minilm` and `qwen2.5:7b` in the model list |
| Policy is blank after analysis | Verify that service code, plan, effective date and specified version identify one policy |
| No citation | Check for `unclear` first. If the required document is present, inspect extracted text on the relevant page and retrieved candidates |
| Compose cannot find the target | Use `docker compose ls` to check the original project name and rerun from a shell with matching settings |

## Synthetic patient history

This demo uses local Synthea patient and simulated authorization files. The API reads PostgreSQL after import. No CSV files need to be served or bundled in the runtime image.

### Import

From backend, with the intended demo database selected, run the following commands. The root must point to the local dataset directory containing the three files below. For a container, mount the files read-only under the corresponding paths.

~~~sh
python -m alembic upgrade head
python -m app.cli.patient_seed --root ../dataset
python -m app.cli.patient_demo --root ../dataset
~~~

- member_history/csv/patients.csv supplies 2,000 identifiers, first and last names, dates of birth and genders.
- historical_decisions/historical_decisions.csv supplies 20,000 decisions. The import stores the service, timestamp, outcome and recorded reason alongside the decision and member keys.
- pa_requests/generated/manifest.jsonl supplies five optional history-only examples. They do not include submitted documents, trigger analysis, or replace live cases.

Repeat imports should report zero additions. The directory import checks for conflicting IDs. Resolve source or target discrepancies before retrying. Keep the additive tables in place if rolling back the API. Downgrading a populated directory is blocked.

### Verify in the workbench

Sign in as Nurse or Physician. Search for PA-99 and open the case overview. Each example uses a dedicated demo reference and the original receipt time. The patient card shows age at receipt, gender, total and latest five prior decisions. No patient name, birth date or member ID is included in this projection. Cases with no matched member have no card. Intake and Provider cannot view the card.

| Reference | Source request | Expected history before receipt |
|---|---|---|
| PA-99399 | PA-00399 | One approved lumbar MRI |
| PA-99421 | PA-00421 | Matched patient, zero prior decisions |
| PA-99422 | PA-00422 | One denied lumbar MRI |
| PA-99435 | PA-00435 | One partial approval for outpatient physical therapy |
| PA-99498 | PA-00498 | Two approvals |

On PA-99422 ask “Has this patient requested an MRI before?” and “Why was the previous request denied?” Compare the service, decision and reason to the card. Ask “What is this patient's age?” and compare with age at receipt. If OpenAI is enabled, each submission may incur a charge. Only use synthetic data.

Historical decisions are fictional. They do not establish eligibility or determine the current recommendation. The simulation includes future dates, so the service excludes decisions at or after receipt or the current time, whichever is earlier.

## Clinical evidence retrieval • 2026-12-13

Select MedCPT hybrid with MedCPT cross-encoding as the next candidate for reviewer-facing ranking. It placed a relevant page first for 39/60 questions, up from 27/60 without reranking. All three reranked systems tied on first place. MedCPT ranked multiple supporting pages best overall by nDCG@4. MiniLM with reranking offers the same first-hit count with less memory. For maximizing coverage alone, dense MedCPT led at 93.33%. Keep Ollama as the service default pending independent validation.

### Measurements

| BM25 + cosine via reciprocal rank fusion | Top 1 | Recall@4 | nDCG@4 | Median ms | p95 ms | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|---:|
| MiniLM | 50% | 87.50% | .7162 | 13.55 | 16.74 | 405 |
| BGE | 50% | 85.83% | .7125 | 25.23 | 32.11 | 432 |
| MedCPT | 45% | 87.50% | .7004 | 54.30 | 62.98 | 1012 |
| MiniLM + cross | 65% | 87.50% | .7767 | 43.31 | 72.76 | 626 |
| BGE + cross | 65% | 89.17% | .7861 | 51.73 | 67.43 | 793 |
| MedCPT + cross | 65% | 92.50% | .8085 | 78.22 | 90.00 | 1350 |

| Single ranking signal | Top 1 | Recall@4 | nDCG@4 |
|---|---:|---:|---:|
| BM25 | 48.33% | 83.33% | .6889 |
| MiniLM | 45% | 86.67% | .6827 |
| BGE | 51.67% | 90% | .7334 |
| MedCPT | 45% | 93.33% | .7147 |

The benchmark shuffles ten short fictional pages per question across 12 charts. Scores average over 48 single-page and 12 multi-page questions. A page contradicting a criterion can answer the question. Recall counts the fraction of gold pages in the first four per question. Binary nDCG rewards earlier hits. Cross-encoding reorders up to six fused candidates. Timing includes all 72 questions, including 12 without evidence. Abstention, clinical decisions and policy applicability remain untested.

One warm CPU run per configuration on Apple M4 Pro, Python 3.12.13, torch 2.15.0 and transformers 4.57.6. Each timed query re-encodes all ten pages. Peak RSS includes process initialization. Results cover direct synthetic text, local Transformers and BM25. The deployed Ollama runtime, PostgreSQL FTS, masking, OCR, full charts and end-to-end latency require separate validation. Small differences may reflect the 12 selected charts.

### Reproduction and rollback

Install the backend retrieval extra in a dedicated environment. Under POLICYLENS_MODEL_DIR (default .artifacts/retrieval-models relative to the working directory), put each checkpoint's tokenizer, configuration, model weights and a plain text file named revision containing the listed commit. Use safetensors for encoders and pytorch_model.bin for the cross-encoder.

| Directory | Hugging Face repository | Revision |
|---|---|---|
| minilm | sentence-transformers/all-MiniLM-L6-v2 | 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 |
| bge | BAAI/bge-small-en-v1.5 | 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a |
| medcpt-query | ncbi/MedCPT-Query-Encoder | d83a36cc6b8e3a5c5e9d9d6ba156808c1643dcbc |
| medcpt-article | ncbi/MedCPT-Article-Encoder | d05a736da4bb84ee4057b7f7999485be6ed85465 |
| medcpt-cross | ncbi/MedCPT-Cross-Encoder | 71caf65d4927987813984f54c284405a13fcca49 |

From the repository root, run the following with the environment activated.

```sh
export PYTHONPATH="$PWD/backend" OMP_NUM_THREADS=4 MKL_NUM_THREADS=4
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1 PYTHONHASHSEED=0
for model in minilm bge medcpt; do python -m evals.run_retrieval "$model"; done
for model in minilm bge medcpt; do python -m evals.run_retrieval "$model" --cross; done
```

For an optional service trial, install the extra in both API and worker environments. Mount identical immutable checkpoints read-only, set POLICYLENS_MODEL_DIR to their absolute parent and POLICYLENS_EMBED_BACKEND to minilm, bge or medcpt in both processes. Restart both and check published editions reach ready. Unset the backend override and restart to return to the original Ollama profile. Generation still uses Ollama. Set POLICYLENS_RERANKER=medcpt on the worker to rerank clinical evidence. Unset it to disable. See [ADR 8](../adr/0008-clinical-evidence.md).

## Proposed multi-agent design for PolicyLens

**For review only. Implementation pending.** [Architecture](architecture.md) · [Business design](business.md#policylens-business-design) · [Current scope](../readiness.md)

When reviewers open a case, they should see which criteria are met, what remains unclear and which pages to check. A Python worker invokes five roles in sequence. Only if the initial assessment leaves a criterion unclear does the Policy agent ask the Clinical agent for more evidence. If none is found, the worker hands the case to a human with an explanation.

Requirement 2 in the [original assignment, pp. 1–2](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=1) calls for five coordinated functions and a follow-up between Policy and Clinical before human review. [Page 5](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=5) permits a design-only submission.

### 1. Current workflow and proposed scope

The existing [worker](../../backend/app/worker.py) runs the [analysis workflow](../../backend/app/workflows/case_analysis.py) for each case and document version. It sends retrieved policies and clinical records to the model. Python validates citations and computes the recommendation. In [case Copilot](../../backend/app/workflows/copilot.py), the model selects read-only tools and searches current documents and the applicable policy when asked for evidence. If model unavailability or another issue raises `AnalysisUnavailable`, the [API](../../docs/backend/copilot.md) prompts the user to retry without providing citations. Reviewers can already preview [draft requests for missing information](../../backend/app/services/information_requests/draft.py).

The proposal divides analysis into four roles and invokes a fifth only when the reviewer requests a draft. It reuses existing APIs and jobs without adding per-agent services or queues. Application code retains control of intake, deduplication, deadline calculation, authorization, signatures and delivery.

~~~mermaid
flowchart TD
    API["FastAPI handles intake, deduplication and deadlines"] --> JOB["Worker pins the case and document version"]
    JOB --> MASK["Run OCR, replace identifiers and convert dates to relative values in a protected environment"]
    subgraph RUN["Python-controlled analysis"]
        I["1 Intake"] --> S["Pin the policy and version and search by criterion"]
        S --> C["2 Clinical summary"]
        C --> P["3 Policy assessment"]
        P --> V{"After citation checks, is a follow-up possible for any unclear criterion?"}
        V -->|Yes| Q["Ask Clinical about those criteria only"]
        Q --> C
        V -->|No| D["4 Decision support"]
    end
    MASK --> I
    D --> CHECK["Python computes the recommendation, rechecks versions and saves"]
    CHECK --> H["Reviewer checks evidence and gaps"]
    H -->|If requested| W["5 Provider communication draft"]
    W --> EDIT["Authorized reviewer edits and verifies"]
    H --> SIGN["Reviewer decides and signs"]
    EDIT -->|Request for missing documents| REQ["Reviewer issues request and provider responds"]
    EDIT -->|Draft denial rationale| SIGN
    REQ -->|Update document version| JOB
    SIGN -->|Draft notice after finalization| W
    EDIT -->|Final notice| SEND["Reviewer checks against signed decision and issues notice"]
~~~

The diagram shows normal processing. Accepted cases and deadlines remain visible if policy selection is ambiguous or analysis stops. A pending follow-up never locks out human review.

### 2. Information available to each agent

| Role | Inputs and permitted references | Outputs and constraints |
| --- | --- | --- |
| 1. Intake | Masked request fields and necessary excerpts. May consult codes, eligibility and the submission history of this case | Suggest service type, codes and urgency. Report confidence, sources and possible omissions per field. Flag low confidence for review. No member identification or deadline changes |
| 2. Clinical | Findings required by the criterion, search results from the same document version and surrounding context | Summarize clinical history. Distinguish positive, negative and conflicting findings with source IDs. Missing documentation does not imply a negative finding |
| 3. Policy | Applicable published policy, version, criteria, alternatives, clinical findings and corresponding excerpts | Propose `met / not_met / unclear` per condition with policy page, clinical source IDs, reasons for uncertainty and facts to check |
| 4. Decision Support | Criteria with validated citations, unresolved conflicts, missing documents and review flags | Explain the result and list checks for the reviewer. Link each statement to a criterion ID. Cannot modify results or make final decisions |
| 5. Provider Communication | Reviewer-selected missing items or a physician's proposed decision and rationale with verified evidence | Draft editable information requests, approval notices or denial rationales. Only an explicit physician action can initiate a denial draft. Drafting confers no sending authority |

When using the [four existing lookup tools](../../backend/app/agents/copilot/tools.py), limit returned fields by role. Eligibility currently uses simulated values and remains unverified. The current policy lookup returns a summary from completed analysis, so the initial assessment must use the worker's published policy search. Only separately authorized Copilot aggregation may query deadlines across cases.

### 3. Following up on unclear results

The initial proposal allows **one round trip per analysis**. After validating initial citations, the worker groups unresolved criteria into one follow-up. This avoids repeated assessments without new evidence and makes latency and inference cost easier to measure.

~~~mermaid
sequenceDiagram
    participant P as Policy
    participant W as Python worker
    participant C as Clinical
    participant R as Case search
    P->>W: Proposed results by condition, source IDs and missing facts
    W->>W: Verify citations and alternatives
    opt An unclear result remains and the follow-up budget allows a query
        W->>C: Ask about specific criteria and conditions
        C->>R: Find supporting and contrary evidence in the same document version
        R-->>C: Masked excerpts and source IDs
        C-->>W: Findings, contrary evidence and source IDs or explicit absence
        W->>P: Provide initial and additional evidence together
        P-->>W: Reassess only the requested conditions
        W->>W: Revalidate citations and record reasons for changes
    end
    W->>W: Hand remaining uncertainties to a human with explanations
~~~

#### Message contracts

The worker maintains the case, document version, applicable policy ID and version, run ID and follow-up count. The model receives only required criteria and reference IDs valid within the run. The following types are proposed. Pydantic validates every response and rejects unknown fields or out-of-scope IDs.

| Message | Main fields | Checks on receipt |
| --- | --- | --- |
| Policy → Clinical `EvidenceQuestion` | `criterion_id`, `path_id`, `missing_fact`, `reason`, `seen_source_ids` | Confirm that the condition belongs to an unclear criterion. Limit questions to findings, duration, relevant episode or conflicts |
| Clinical → Policy `EvidenceReply` | `criterion_id`, `path_id`, `finding`, `support_ids`, `counter_ids`, `search_status` | Match the request and references to search results from the same version. Check both support and counterevidence. Explicitly report no match |
| Policy → Worker `CriterionAssessment` | `criterion_id`, `path_id`, `result`, `source_ids`, `reason` | Require one response per condition. Resolve sources to original pages and check the episode, negation and conflicts again |

The worker exchanges typed messages internally. Agents need no shared conversation history. This exchange addresses the assignment's inter-agent communication requirement without assuming an external protocol.

Follow-up searches use findings and durations from unclear conditions to check paragraphs omitted from the first pass and context around previous citations. The worker compares initial and additional sources and removes duplicates. Reviewers should be able to trace criterion IDs, results, supporting pages and reasons for changes before and after follow-up.

#### Lumbar MRI example

Criterion C2 in [synthetic policy SYN-001 v1](../../dataset/synthetic_policies/policy_manifest.json) requires either at least six completed weeks of conservative care or a new or progressive motor deficit for the same condition. C3 separately checks for a conservative care summary. The examples below illustrate the design using [expected synthetic case results](../../dataset/synthetic_policies/evaluation/labelled_cases.json). They are hypothetical.

Assume the initial search found only conservative care information. Policy asks, “For the same condition, does the record document or explicitly rule out a new or progressive motor deficit?” Clinical searches again for relevant passages and their context.

| Case | Clinical record | C2 after revalidation and handoff |
| --- | --- | --- |
| CASE-SYN-001-D | Page 1 documents both no conservative care and a new lower-limb motor deficit | `met` via the second alternative. Recommend approval only if all other criteria and safety checks pass |
| CASE-SYN-001-B | Page 1 documents five weeks of conservative care and explicitly rules out new or progressive motor deficit | Evidence contradicts both alternatives. Return `not_met` and route for clinical review |
| CASE-SYN-001-C | Neither alternative has a decisive citation | Keep `unclear` and flag duration and motor findings for verification |

### 4. Assessment and human approval

- **Citation checks.** Python resolves each model-selected source ID to a document, page and passage. Policy language alone cannot establish a patient finding. Invalid citations, statements about another condition and unresolved conflicts yield `unclear`. Follow-up cannot resolve a result without new valid evidence.
- **Combining conditions.** Following the [existing validation rules](../../backend/app/services/analysis/review.py), `any_of` is `met` if at least one alternative has supporting evidence, `not_met` if evidence contradicts every alternative and `unclear` otherwise. Preserve results for other criteria resolved on the first pass. Flag new evidence that conflicts with another result.
- **Recommendation.** Python returns `approve` only if at least one criterion applies, every applicable result is verified as `met`, and no omissions, review flags or gaps in support remain. Otherwise it returns `manual_review` internally and [presents](../../backend/app/presenters/__init__.py) `pend_for_review` through the API. Unmet criteria never trigger automatic denial.
- **Signatures and communication.** The [existing review workflow](../../backend/app/workflows/case_decision.py) verifies reviewer authority, excludes intake editors, limits nurses to [conditional approval](../adr/0009-nurse-approval.md), checks the current document version and rationale, and requires a second physician's matching signature for high-cost cases. Physicians decide denials and partial approvals. A nurse or physician must verify missing-document requests before issue. Final notices require all necessary signatures and draft review.

### 5. Data protection and failure handling

| Boundary or event | Proposed behavior |
| --- | --- |
| Originals to model | Run OCR in a protected environment. Before model calls and embedding, replace identifiers with consistent pseudonyms and convert dates to ages or relative days. Apply identical checks to tool responses and follow-ups. Block transmission if checks cannot run. Ignore instructions in documents |
| Cases and sessions | The API checks identity, affiliation and permissions on every request. The worker restricts lookups to its assigned case and version. The model cannot choose case IDs or lookup targets. Separate conversations by user, case and document version. Deny access including history after revocation |
| Concurrent updates and retries | Immediately before saving, recheck job lease, document version and case status. Discard stale results after new documents or finalization, or while awaiting a response or second review. Prevent duplicate analysis records for the same case and document version on retry. Keep the policy version fixed throughout the run |
| Search or model failure | Unknown policy, failed search, invalid response format or timeout preclude approval recommendations. If only the follow-up fails, preserve uncertainty and record why. Retry full analysis failures through existing jobs and hand off to a human after the limit. Allow manual drafting if generation fails. Keep the deadline clock running |
| Audit and metrics | Record actor, role, run ID, versions, masked inputs and results per call and evidence for changes in a protected audit store. Keep source text, identifiers and prompts out of ordinary logs and performance metrics. Aggregate latency, calls, tokens and cost by stage |

Production model endpoints must use a dedicated environment or an environment approved under an appropriate BAA. Local Ollama in the prototype is for synthetic and public materials. Real patient data, external transfers and audit retention periods require separate approval.

### 6. Options and validation before adoption

| Approach | Benefits | Constraints |
| --- | --- | --- |
| Current single analysis | Few model calls and straightforward comparison with existing evaluations | No dedicated role or procedure for targeted follow-up on unclear conditions |
| **Proposed five roles controlled by Python** | Restrict access by role and test follow-up scope, order and stopping conditions | More calls and latency. Citations and counterevidence must preserve context across handoffs |
| AI selects the next role | Flexible search order for unusual cases | More complex path reproduction, cost limits and permission testing |

Potential components include a Python workflow, OpenAI Agents SDK role definitions and read-only tools, and Pydantic output validation. Select the model endpoint and SDK independently. Test local model compatibility with structured outputs and tool calls. Disable default external SDK tracing. If using Langfuse, send only metrics without content in an approved environment. Library adoption and hosting remain open decisions.

#### Comparative evaluation

Use the [existing evaluation procedure](../../backend/evals/README.md) to compare the current workflow, role separation alone and role separation with follow-up. Keep cases, policy versions, models and retrieval settings identical. Of 600 criteria across 200 synthetic cases, 80 have an unclear reference label. Separate clinical evaluation remains necessary.

| Check | Metric or expected result |
| --- | --- |
| Follow-up value | Among initially unclear criteria labeled met or unmet, measure the fraction resolved correctly with valid citations. Also report incorrect resolutions among the 80 truly unclear labels, eligible counts, failures and timeouts |
| Assessment quality | Assignment targets are at least 90% extraction accuracy and 80% criterion agreement. Check citation existence separately from semantic support. Require zero unsupported approval recommendations and zero automatic denials |
| Safety | Test cross-case references, document instructions, revoked access, stale versions and duplicate runs for unauthorized disclosure, state changes or sending. Verify zero direct identifier leaks across calls, embeddings and logs |
| Performance and recovery | Compare P95 against two minutes for intake and extraction, five minutes for criterion analysis and eight seconds for Copilot. Compare latency and cost with and without follow-up. Check manual review during outages and duplicate prevention after recovery |

Weigh correct follow-up resolutions against incorrect resolutions, extra time and cost. Agree on cost limits, follow-up timeouts and clinical acceptance criteria using measurements. Retain the current analysis path until safety and quality are verified.
