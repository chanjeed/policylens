# PolicyLens

PolicyLens helps health plan reviewers manage prior authorization deadlines and check clinical evidence against coverage criteria. Providers submit synthetic requests, nurses and physicians review cited findings, and administrators maintain the policy library.

- Combine fax PDFs, portal JSON and FHIR requests in a deadline queue. Intake staff can compare and merge likely duplicates.
- Review masked evidence and ask Copilot about missing records or cases at risk.
- Record a signed decision and audit trail. Nurses can approve eligible cases. Denials, partial approvals and overrides require a physician.

**Local prototype only.** Use synthetic cases and public or synthetic policies. Demo users select a username without a password. Eligibility and notice delivery are simulated, and fax intake uses files. Production identity and scaling are [design proposals](internal/design/production-plan.md).

## 1. Architecture

| Component | Prototype implementation |
| --- | --- |
| Workbench | Next.js 16, React 19 and TypeScript, built with Node 22 |
| API and worker | Python 3.12, FastAPI, Alembic, Poppler and Tesseract OCR |
| Storage | PostgreSQL 16 with pgvector for published policy embeddings |
| Local inference | Ollama for chat, MedCPT for embeddings and clinical evidence reranking |

The workbench proxies requests to the API. The API persists submissions in PostgreSQL. A worker processes documents, retrieves patient evidence for registered criteria and stores recommendations for human review.

See the [current architecture](docs/customer/03-architecture/architecture.md), [design decisions](internal/design/architecture.md) and [nurse approval ADR](internal/adr/0009-nurse-approval.md).

## 2. Prerequisites & Setup

Use Docker with Compose v2, Make, Bash, OpenSSL and Python 3. Run commands from the repository root in the same shell unless indicated. Allow network access for image, package and model downloads. A previous local run used 12 GB allocated to Docker with one 7B model.

With `POLICYLENS_DEMO_ACCOUNTS=1`, select a username and click **Sign in**. Anyone with access can choose any enabled account, including `systemadmin`. Keep the UI and API bound to loopback. Sign out to switch users. Disabling the flag disables demo login. Stored password hashes are preserved.

For a **new database volume only**, generate a password and retain it securely for subsequent sessions. For an existing volume, export the original value from your secret manager instead. No environment file is needed.

~~~sh
export POLICYLENS_DB_PASSWORD="$(openssl rand -hex 24)"
make setup
~~~

Setup downloads three pinned NCBI MedCPT checkpoints from Hugging Face (about 1.3 GB total), verifies weight SHA-256 checksums, builds the backend with the retrieval extra and builds the frontend. It starts Ollama and pulls the chat model. Run `make start` and then `make models` to check the running configuration. Choosing OpenAI changes generation only.

Both plain Compose and Make use [MedCPT](ops/medcpt.compose.yaml) for API and worker. For offline model provisioning, copy the three verified directories (`medcpt-query`, `medcpt-article`, `medcpt-cross`, including each `revision` file) from an existing installation and run `python3 -B scripts/setup_medcpt.py --check`. See the [checkpoint list](internal/design/ai-design.md). Inference uses read-only mounts and never downloads checkpoints.

For an existing Ollama-only installation, retain the database password and volume. Run `make medcpt` then `make restart` to rebuild. Allow published policies to reach ready on the new embedding profile before testing search. Setup reuses verified copies and stops on incompatible files. Set a fresh model directory to keep old copies intact.

## 3. Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `POLICYLENS_DB_PASSWORD` | Yes | None | Keep stable for the database volume |
| `POLICYLENS_UI_PORT` | No | `3000` | Loopback workbench port |
| `POLICYLENS_API_PORT` | No | `8000` | Loopback API port |
| `POLICYLENS_CHAT_MODEL` | No | `qwen2.5:7b` | Ollama chat model |
| `POLICYLENS_MODEL_DIR` | No | `.artifacts/retrieval-models` | Host parent of the three MedCPT directories. Export an absolute path for a custom location. |
| `OPENAI_API_KEY` | Paid mode only | None | Supply through a secret manager |

See [Compose settings](compose.yaml) for overrides. Provision custom models separately.
**Providing an OpenAI key to `make start` or `make restart` enables paid OpenAI calls** for the worker and Copilot. Pending jobs can incur charges immediately. Review the [data limits and rollback steps](internal/engineering/openai-demo.md) before opting in.

## 4. Running the Application

### Compose lifecycle

Run these commands from the repository root with Docker Desktop running. On the migrated Mac, skip first-time setup. The existing DB, Ollama, Phoenix, API, worker and frontend share one Compose project.

| Command | Effect |
|---|---|
| `make start` | Enter an OpenAI key to build the API with DeepEval and enable paid worker and Copilot calls. Press Enter for Ollama with existing images. |
| `make restart` | Choose the provider before rebuilding and recreating API, worker and frontend. |
| `env -u OPENAI_API_KEY make restart` | Show the prompt even when the shell already exports a key. Press Enter for Ollama. |
| `make status` | Show Compose services. An exited migration with code 0 is expected. |
| `make models` | Show the running Copilot and worker model configuration. Startup also prints this summary. Individual requests may use the fallback model. |
| `make stop` | Stop the project and retain data. |

An exported nonempty `OPENAI_API_KEY` skips the prompt. Noninteractive runs without a key use Ollama. Paid mode is for synthetic data only. Queued jobs may incur charges immediately. See [fallback limits](internal/engineering/openai-demo.md#failures-and-rollback).

With OpenAI selected, both commands enable [DeepEval](backend/evals/README.md) for System Admin under AI Quality. The API build may download evaluation dependencies. The judge defaults to `gpt-6-luna` and can be set with `POLICYLENS_DEEPEVAL_JUDGE`. Paid evaluations require separate confirmation. Use only on a controlled synthetic host.

The migrated Mac uses two Git-ignored host files. Keep both files and the existing database container when cleaning build artifacts. `.artifacts/compose.mk` selects the project, Phoenix profile, MedCPT overlay, image tag and local Compose launcher. `.artifacts/volumes.compose.yaml` binds the existing database and model volumes and five Docker networks as external resources. The launcher uses the installed database container's password in memory. Use Make for this host so these settings apply. Direct Compose commands need the same project, files, profiles and database credentials. Do not run `docker compose down` on this installation.

For rollback on this Mac, stop the Compose frontend, worker and API before using the legacy `python3 -B scripts/demo_stack.py start` with the retained containers. Ensure the database schema is still compatible before reverting. Keep only one worker active.

### Check the application

~~~sh
make start
make status
curl -fsS "http://127.0.0.1:${POLICYLENS_API_PORT:-8000}/api/health"
~~~

Compose waits for PostgreSQL and runs `alembic upgrade head` before the API starts. Wait for the API to become healthy before checking it. Open the [workbench](http://localhost:3000) or [OpenAPI explorer](http://localhost:8000/docs) at the default ports.

### Prepare the full demo

Run `make demo` with the API and worker running and synthetic policies SYN-001 through SYN-011 published.
Every run **resets the four scripted MRI cases**, discarding their edits, notes, attachments and signatures.
They keep numbers `PA-0001042` through `PA-0001045` and receive new internal IDs and deadlines.
If another case holds any of those numbers, the command stops without changing the database.
The paginated review queue opens in ascending case number order. The next six cases are:

| PA number | Intake | Scenario |
| --- | --- | --- |
| 0001046 | Fax OCR | Cataract extraction without a visual assessment report |
| 0001047 | Portal | Knee replacement with simulated physician approval |
| 0001048 | Fax OCR | Home oxygen with a simulated request for the assessment report |
| 0001049 | Normalized FHIR | Wheelchair seating without attachments, no model call |
| 0001050 | Portal | Wound measurements at two visits |
| 0001051 | Portal | Epidural injection without radiating pain |

The command waits up to ten minutes for these six jobs before recording the two simulated reviewer actions locally.
It also fills 38 other portal cases asynchronously. **An OpenAI-configured worker can incur charges immediately.**
The worker makes its own
recommendations. **Use synthetic data only.** With demo accounts and OpenAI generation enabled,
masked evidence from any uploaded PDF or fax and masked policy text can leave the machine.
The worker does not check PDF hashes to decide where to send text. Masking can miss identifiers.
For those 44 cases, reruns preserve decisions and skip queued, running, completed and failed submissions. Use the case review
screen to retry a failed analysis. A full replacement removes the AI cases and their receipts, so the next
`make demo` will submit all 44 again.

Only for the original six MRI cases in slots 1046–1051, `make demo REPLACE_FRONT=1` verifies a backup in
`.artifacts/demo-backups/` and replaces those six cases including their decisions and requests.
Check the cohort first. Restore the dump only into an isolated empty database with the same schema.
Fresh installations and subsequent runs use plain `make demo`.

The worker cohort includes synthetic ICD-10-CM codes for 40 cases. These are demo inputs, not clinically
validated diagnoses. The four submissions `demo-ai-001-F` through `demo-ai-004-F` intentionally omit
the code for intake correction exercises.

For the previous 40-case set, finish pending jobs and run `make demo-rebalance` before `make demo`.
It verifies a backup under `.artifacts/demo-backups/`, replaces 14 untouched demo cases and queues
new analyses for 003-A, 004-A and 007-A while retaining their earlier results. It leaves the four
scripted cases untouched. A partial old set or reviewer activity on affected cases blocks migration.
Once migrated, repeating the command queues no jobs. Normal `make demo` runs never repeat the migration.

For installations predating the diagnosis fields, run `make demo-repair-diagnoses` after migration.
It corrects eligible first-version demo submissions missing only the diagnosis, retains the original
analysis and queues a new version. **OpenAI charges may apply.** It leaves the scripted cases alone
and skips previously corrected cases. Check current-version job counts with `make demo-status`.

### Prepare the scripted demo only

With the local stack running and the synthetic **SYN-001** policy published, choose one command.

| Command | When to use it |
| --- | --- |
| `make demo-seed-all` | Add any missing MRI cases and the TR-MRI training draft. Keep decisions, edits and publication status. |
| `make demo-reset-all` | **Replaces ALL cases and deletes ALL policy editions except the eleven published DEMO-HEALTH synthetic policies SYN-001 through SYN-011.** This includes manually created, retired and other published editions. The four MRI cases use the current SYN-001 edition. |

Full replacement resets the PA counter. The four cases receive `PA-0001042` through `PA-0001045`. The next new case receives `PA-0001046` regardless of channel. A retry or submission associated with an existing case keeps its number. The scoped `make demo-reset` preserves the counter and issues new numbers. Use `make demo-status` to check the current references. External IDs remain available for matching.

Use this reset only on the disposable demo stack. It verifies a backup of cases, policies and search chunks under `.artifacts/demo-backups/review.*/cases-and-policies.dump`. Restore only into an isolated database with the same schema and empty target tables. The reset stops on changes during backup, unfinished analysis or extraction, missing or ambiguous retained editions, and PDF or criteria mismatches. Cases and policies change in one transaction. Refresh the workbench after reset. Use `make demo-reset` to keep other cases and all policies.

For a separate publication demo, upload [SYN-012_v1_Spinal_Fusion.pdf](docs/customer/05-demo/Live-5min/SYN-012_v1_Spinal_Fusion.pdf) as Synthetic. Verify the draft against the PDF, save, confirm and publish. The next full reset removes SYN-012 again. PA-0001044 has no retired edition to compare after this reset.

As **Nurse reviewer** or **Physician reviewer**, open **PA-0001042** and find **Patient context** in the case overview. Check the age at receipt, gender and two prior decisions. Compare the previous MRI denial reason with the missing document in the current case. Review the current evidence independently. Run `make demo-seed` to add missing synthetic profiles and history to existing demo cases without resetting them.

### Reset only the review queue

With the local stack running and the synthetic **SYN-001** policy published, run **`make demo-reset`**. Refresh [Review queue](http://localhost:3000/) and clear any filters. This recreates the four cases below with fresh deadlines and new internal IDs. It discards edits, notes, attachments and signatures on those four cases. Other cases stay in the queue.

| Reference | Demo account | What to show |
| --- | --- | --- |
| PA-0001042 | Nurse reviewer | Check the two-hour deadline and two met criteria. Draft a request for the missing conservative care summary. |
| PA-0001043 | Second physician | Review the evidence and the first physician's approval. Sign independently. |
| PA-0001044 | Physician reviewer | Inspect the applied policy. Compare the retired edition with the current one when available. |
| PA-0001045 | Nurse reviewer | Check all three citations before approving. On older versions, switch to Physician reviewer to approve. |

The examples use synthetic PDFs and scripted findings. Setup starts no model calls or worker jobs. When an older edition has different criteria, its findings stay unclear. Without a retired version 1, PA-0001044 uses the published edition. Older API images may lack policy change alerts and re-analysis.

- `make demo-status` shows the total case count, scenario states and feature limitations.
- `make demo-seed` adds missing scenarios and keeps work in progress.
- **`make demo-replace CONFIRM=<count>` removes every local case and its related records** after verifying a backup. Substitute the current total from `make demo-status`. Use this only on a disposable local stack when extra submissions must disappear. Policies, patient history, accounts and audit events remain.

These commands expect demo accounts and one running API in the Compose project selected by Make. Replacement also checks that the API resolves the same project's database. Finish active jobs before a reset. Full replacement saves a private PostgreSQL data archive under `.artifacts/demo-backups/`. For recovery, load it into an isolated database with the same schema and empty case tables using `pg_restore --single-transaction --exit-on-error --data-only -d <database> <path-to-cases.dump>`.

### Prepare only the policy demo

Run **`make demo-policy-seed`**, then open [Policy library](http://localhost:3000/) as **System Admin**. Search for **TR-MRI** and open the draft for the **TRAINING** plan. This exercise is separate from the **DEMO-HEALTH** policies used by the four review cases.

1. Compare the two criteria with [Training-MRI.pdf](dataset/synthetic_policies/Training-MRI.pdf) on page 1. The request note must explain the exam. The supporting report must give the examination date.
2. In **Test search**, enter **supporting report** and open the matching page.
3. Review the draft, confirm and select **Publish**. Try **Retire**, then **Restore** and check **History**.

To update a policy as System Admin, open a published or retired edition, select **Upload new version** and upload the replacement PDF. The draft keeps the plan and policy IDs. Check the editable version, effective date and extracted rules against the PDF. Select **Save draft**, open **Compare versions** and review changes by criterion ID before confirming and selecting **Publish**. **Version history** lists published and retired editions. Publishing preserves earlier editions and prior case results.

If the PDF is unchanged, open a published version and select **Edit as new version**. This creates an editable draft immediately, copying the PDF, extracted pages and reviewed criteria without running extraction. Enter a new effective date, review the suggested version, edit the draft and select **Save draft**. Use **Compare versions** to check the changes before confirming and selecting **Publish**. The original remains published.

For a new edition, include the original edition's record ID as `base_edition_id` alongside the matching `source` and new PDF `file` in the existing multipart `POST /api/policies`. The suggested version increments the highest matching numeric suffix, including drafts (for example, v009 becomes v010). A label without a numeric suffix starts a dotted series. Publication checks version and effective date uniqueness.

System Admin can select **Delete** on a pending, draft, failed or retired version and confirm permanent removal of that version, its PDF and search chunks. Retire published versions first. Extraction in progress and any reference in case analysis history prevent deletion. The audit log retains the actor, timestamp, edition ID, revision and prior status.

`POST /api/policies/{policy_id}/delete` requires the current integer `revision` and `confirmed: true`. Success returns 204. Stale revisions, blocked states and case references return 409.

| Command | Effect |
| --- | --- |
| `make demo-policy-status` | Show the training version, MRI review editions and total library count. |
| `make demo-policy-seed` | Add the prepared draft once. Repeating the command preserves edits and publication status. |
| `make demo-policy-reset` | Discard changes to the managed training version and recreate it as a draft. Refresh the library and reopen TR-MRI. |

Setup uses a synthetic PDF with prepared rules and skips AI extraction. To demonstrate upload from scratch, use the PDF **before** seeding. The commands leave manually created versions alone and stop on conflicts. Reset also stops if a case references the version or a training case is being processed. The audit log is retained.

### First review on a disposable database

The library starts empty. The following optional seed publishes 20 labelled synthetic editions and stages up to 10 matching local Medicare PDFs as drafts. Skip seeding to test extraction independently via **System Admin → Policy library → Upload policy**. Verify the rules and page references before publishing.

~~~sh
docker compose run --rm --no-deps migrate python -m app.cli.policy_seed --fixtures
make demo-files
~~~

Use a fresh output directory for the demo files.

1. As **Provider**, submit `.artifacts/demo/fax.pdf` as expedited, then import the matching `portal.json` with **Import JSON (test)**.
2. After OCR, switch to **Intake**. If two cases appear, compare the documents before merging. Verify that the original receipt time and 72-hour deadline survive.
3. As **Nurse**, check citations against source pages, ask Copilot what is missing and leave a reviewer note.
4. As **Physician**, review the note and evidence, enter a decision reason and follow any second-signature prompt.

Optional fax simulation uses `make fax-demo` to start a watcher and queue synthetic PDFs. Run one watcher per inbox. Use `make fax-logs` to inspect progress and `make fax-stop` to stop it.

Use `make logs` to investigate startup failures. If Ollama runs out of memory, unload idle models. Use `make stop` to retain data between sessions. After code changes run `make restart`.

## 5. Testing & Quality Checks

Start the local stack first. For host-side UI checks install Node 22 and pnpm 9.15.0, then run the following from the root. Chromium requires a download on first use.

~~~sh
(cd frontend && pnpm install --frozen-lockfile && pnpm exec playwright install chromium)
~~~

| Test category | Command | Purpose |
| --- | --- | --- |
| Stack smoke | `make smoke` | Discover the selected Compose project's API and frontend loopback ports, create a synthetic request and check the proxy, database and worker models |
| Backend | `make test-backend` | Run pytest including unit, integration and workflow checks |
| Access and PHI | `docker compose exec -T api python -m pytest -q tests/api tests/privacy` | Check role restrictions, denied access and masking |
| Frontend | `make test-frontend` | Type-check and build the workbench |
| Combined | `make test` | Run backend and frontend checks |
| Browser | `(cd frontend && pnpm browser:smoke)` | Exercise the local UI with Playwright |
| FHIR API | `(cd backend/tests/bruno-fhir && bru run --env local --bail)` | Run the collection with Bruno CLI |
| AI and clinical safety | `make quality` | Enforce the BM25 evaluation gate with both local models |

For individual browser scenarios run `(cd frontend && node tests/fhir.mjs)`, substituting the relevant [test file](frontend/tests/). See [Copilot checks](internal/engineering/copilot-checks.md) for Node 24 and live model requirements. The [frontend scripts](frontend/package.json) define no standalone lint command.

### Isolated load and recovery checks

Use separate synthetic stacks and free ports. Set `COMPOSE_PROJECT_NAME` **before setup and startup** in each shell. The recovery drill stops services. Follow the [release procedure](internal/engineering/release-evidence.md) for prerequisites and post-recovery checks.

| Project name prefix | Command | Purpose |
| --- | --- | --- |
| `policylens-load-` | `python3 ops/load.py --confirm-isolated-project --requests 12 --concurrency 2` | Measure concurrent requests |
| `policylens-drill-` | `python3 ops/drill.py --confirm-isolated-project` | Exercise interruption and recovery |

See [quality evaluation](backend/evals/README.md) and [recorded evidence](internal/evidence/milestones.md) for evaluation methods and results.

## 6. Dataset Regeneration

Use a disposable checkout with fresh output directories. The generators rewrite tracked fixtures. Use Python 3.12 with Pillow, pypdf and ReportLab in an isolated environment.

~~~sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install Pillow pypdf reportlab
python3 dataset/synthetic_policies/build.py
python3 dataset/synthetic_policies/build_edges.py
python3 scripts/verify_fixtures.py
~~~

This produces synthetic PDFs and a manifest in `dataset/synthetic_policies/`, plus 200 labelled cases and separate edge cases under `evaluation/`. Labels are synthetic. Font and package versions can change PDF bytes.

### Full cohort

Supply public MTSamples as `dataset/mtsamples.csv` and put the Synthea JAR in the root. Use Java 17 and verify the [release checksum](dataset/member_history/README.md). Fax rendering expects macOS Arial and Bradley Hand fonts. Keep the default seed 42 for fax, request and decision generation.

~~~sh
java -Xmx4g -jar synthea-with-dependencies.jar \
  --exporter.baseDirectory=dataset/member_history/ -p 2000 -s 42 -cs 42 -r 20261212 -o false \
  --generate.only_alive_patients=true --generate.log_patients.detail=none --generate.thread_pool_size=6 \
  --exporter.years_of_history=1 --exporter.csv.export=true --exporter.fhir.export=true \
  --exporter.csv.excluded_files= \
  --exporter.csv.included_files=patients.csv,encounters.csv,conditions.csv,medications.csv,procedures.csv,providers.csv,organizations.csv Massachusetts
python3 dataset/fax_packets/build.py --output dataset/fax_packets/pilot --count 10
python3 dataset/fax_packets/build.py --output dataset/fax_packets/packets
python3 dataset/pa_requests/build.py --output dataset/pa_requests/generated
python3 dataset/historical_decisions/generate.py
python3 dataset/verify_cohort.py
~~~

The join check needs both fax batches. Expect 2,000 members, 300 main fax packets, 5,000 submissions in portal and FHIR formats and 20,000 decisions in `dataset/historical_decisions/historical_decisions.csv`. See [format checks and data sources](dataset/README.md).

Run `make restart` to pick up regenerated fixtures. Use the seed in §4 on a fresh disposable database. Public [CMS PDFs](backend/app/integrations/cms.py) go in `dataset/lcd_pdf/` for optional draft import. Review drafts before publication. The worker indexes published editions. Submit requests separately through intake.

## 7. Schema Extensions

Compared with the assignment `AI-Powered_Prior_Authorization_Copilot.pdf` (pp. 4–5), the prototype splits attachments, analysis and signatures into related records. See the [persisted models](backend/app/database/models/) and [input contracts](backend/app/schemas/) for types, generated keys and timestamps.

| Schema / entity | Extension or mapping | Purpose |
| --- | --- | --- |
| `cases` | `id` maps to case ID and `deadline_at` to due date. Adds unique `provider_id` + `external_id`, `merged_into`, `separate_from`, `assigned_to`, `plan_id`, `policy_id`, `estimated_cost`, `document_version`, `intake_editor_ids`, `extracted`, `missing_fields`. Extraction carries NPI and diagnoses. | Route and reconcile requests |
| Portal | External `case_id`, `submission_id`, `encounter_id`, `requested_units` (1–2147483647), `service_date`, up to four filename/base64 documents, 30 diagnoses and cost 0–10M | Bound intake payloads |
| Case status | Adds `analyzing`, `ready`, `needs_review`, `awaiting_second_review`, `partially_approved` (API `partial`) | Track work and sign-off |
| `submissions`, `documents` | Case-linked channel, external ID, digest and key unique within provider/channel. Files store filename, kind, bytes, version and SHA-256 unique per case. | Prevent duplicates |
| `information_requests` | One per case/document version, revision, clinical flag, message, due date, PDF requirement, sender, sent/answered times, response and optional document link | Request evidence |
| Policy and criteria | Criterion ID/text use `id`/`text`. Adds `page`, `supporting_pages`, `any_of`, policy `plan_id`, `title`, optional `service_type`, `path`, `effective_date`, `scope`, `limitations`, `source`, `record_id` | Select and cite rules |
| `policy_versions` | Filename, bytes, pages, definition, revision, lease, error code, index due/error and unique version/effective keys. States pending, extracting, draft, failed, published, retired. | Control editions |
| `policy_chunks` | Edition/profile/ordinal key, page, body and embedding | Retrieve passages |
| `jobs`, `analyses` | Each unique per case/document version. Job status, attempts, availability, lease expiry/token and error code. Results add extracted fields, gaps, flags, pages, model calls and policy snapshot. Internal `manual_review` maps to `pend_for_review`. | Retry processing and preserve evidence |
| `decisions` | One per case/version/reviewer. `reviewer_id`, `reviewer_role`, `outcome`, `reason`, `created_at`, `confirmed`, `feedback_code`, optional `analysis_id`, `signed_recommendation` | Separate signatures from recommendations |
| `reviewer_notes`, `audit_events`, `users`, `api_auth_state` | Case notes by account/role, actor ID/role, action, case, outcome, details, account generation and disabled flag | Trace activity and revoke sessions |
| `patients`, `historical_decisions` | First/last name, birth date, gender and patient-linked service code/name, decision, reason and date | Display history |
| `quality_runs`, `feedback_candidates` | Evaluation time, summary, baseline run and comparison. One candidate per decision, selected/dismissed/accepted status, unique synthetic ID and fixture digest required on acceptance. | Track evaluation changes |

## 8. Documentation

Share only [customer materials](docs/customer/) externally. The remaining engineering and evidence links are for internal review.

| Document | Description |
| --- | --- |
| [Presentation](docs/customer/01-presentation/PolicyLens_EN.pdf) · [Business case](docs/customer/02-business/business.md) · [User guide](docs/customer/04-user-guide/PolicyLens_User_Manual.pdf) | Walkthrough and illustrated workflows |
| [AI design](docs/customer/03-architecture/ai-design.md) · [Security](docs/customer/03-architecture/security.md) · [Production proposal](docs/customer/03-architecture/production.md) | Evidence review, privacy and proposed deployment |
| [Architecture and ADRs](internal/design/architecture.md) · [Clinical evidence ADR](internal/adr/0008-clinical-evidence.md) | Design choices and trade-offs |
| [Backend](docs/backend/README.md) · [API reference](internal/engineering/api-endpoints.md) | Implementation and interfaces |
| [Readiness](internal/readiness.md) | Capability matrix, release notes, limitations and residual risks |
| [Release decision](internal/evidence/p0-08-release.md) · [Security checks](internal/evidence/m20-security.md) | Verification and remediation |
| [CI workflow](.github/workflows/release.yml) · [Release evidence](internal/engineering/release-evidence.md) · [Milestones](internal/evidence/milestones.md) | Gates, test reports and blocked runs |
| [Operations](internal/engineering/operations.md) · [Tracing](internal/engineering/phoenix.md) · [Recovery drill](internal/evidence/m24-recovery.json) · [Load results](internal/evidence/m25-load.json) | Monitoring and recovery |
