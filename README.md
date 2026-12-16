# PolicyLens

PolicyLens helps health plan reviewers manage prior authorization deadlines and check clinical evidence against coverage criteria. Providers submit synthetic requests, nurses and physicians review cited findings, and administrators maintain the policy library.

- Combine fax PDFs, portal JSON and FHIR requests in a deadline queue. Intake staff can compare and merge likely duplicates.
- Review masked evidence and ask Copilot about missing records or cases at risk.
- Record a signed decision and audit trail. Nurses can approve eligible cases. Denials, partial approvals and overrides require a physician.

**Local prototype only.** Use synthetic cases and public or synthetic policies. Demo accounts are passwordless, eligibility and notice delivery are simulated, and fax intake uses files. Production identity and scaling are [design proposals](internal/design/production-plan.md).

## 1. Architecture

| Component | Prototype implementation |
| --- | --- |
| Workbench | Next.js 16, React 19 and TypeScript, built with Node 22 |
| API and worker | Python 3.12, FastAPI, Alembic, Poppler and Tesseract OCR |
| Storage | PostgreSQL 16 with pgvector for published policy embeddings |
| Local inference | Ollama for chat and embeddings |

The workbench proxies requests to the API. The API persists submissions in PostgreSQL. A worker processes documents, retrieves policy passages and stores recommendations for human review.

See the [current architecture](docs/customer/03-architecture/architecture.md), [design decisions](internal/design/architecture.md) and [nurse approval ADR](internal/adr/0009-nurse-approval.md).

## 2. Prerequisites & Setup

Use Docker with Compose v2, Make, Bash, OpenSSL and Python 3. Run commands from the repository root in the same shell unless indicated. Allow network access for image, package and model downloads. A previous local run used 12 GB allocated to Docker with one 7B model.

For a **new database volume only**, generate a password and retain it securely for subsequent sessions. For an existing volume, export the original value from your secret manager instead. No environment file is needed.

~~~sh
export POLICYLENS_DB_PASSWORD="$(openssl rand -hex 24)"
make setup
~~~

Setup builds the API, worker and web images using the [backend](backend/Dockerfile) and [frontend](frontend/Dockerfile) build definitions, starts Ollama and downloads both default models. The demo uses bundled synthetic fixtures. Full dataset generation is optional.

## 3. Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `POLICYLENS_DB_PASSWORD` | Yes | None | Keep stable for the database volume |
| `POLICYLENS_UI_PORT` | No | `3000` | Loopback workbench port |
| `POLICYLENS_API_PORT` | No | `8000` | Loopback API port |
| `POLICYLENS_CHAT_MODEL` | No | `qwen2.5:7b` | Ollama chat model |
| `POLICYLENS_EMBED_MODEL` | No | `all-minilm` | Local embeddings |
| `OPENAI_API_KEY` | Paid mode only | None | Supply through a secret manager |

See [Compose settings](compose.yaml) for overrides. Provision custom models separately.
**`make up` enables paid OpenAI calls** for the worker and Copilot. Pending jobs can incur charges immediately. Review the [data limits and rollback steps](internal/engineering/openai-demo.md) before opting in.

## 4. Running the Application

~~~sh
make up-local
make ps
curl -fsS "http://127.0.0.1:${POLICYLENS_API_PORT:-8000}/api/health"
~~~

Compose waits for PostgreSQL and runs `alembic upgrade head` before the API starts. Wait for the API to become healthy before checking it. Open the [workbench](http://localhost:3000) or [OpenAPI explorer](http://localhost:8000/docs) at the default ports.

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

Use `make logs` to investigate startup failures. If Ollama runs out of memory, unload idle models. Use `make stop` to retain data between sessions. After code changes run `make build` and restart with `make up-local`.

## 5. Testing & Quality Checks

Start the local stack first. For host-side UI checks install Node 22 and pnpm 9.15.0, then run the following from the root. Chromium requires a download on first use.

~~~sh
(cd frontend && pnpm install --frozen-lockfile && pnpm exec playwright install chromium)
~~~

| Test category | Command | Purpose |
| --- | --- | --- |
| Stack smoke | `make smoke` | Create a synthetic request and check proxy, database and both models |
| Backend | `make test-backend` | Run pytest including unit, integration and workflow checks |
| Access and PHI | `docker compose exec -T api python -m pytest -q tests/api tests/privacy` | Check role restrictions, denied access and masking |
| Frontend | `make test-frontend` | Type-check and build the workbench |
| Combined | `make test` | Run backend and frontend checks |
| Browser | `(cd frontend && pnpm browser:smoke)` | Exercise the local UI with Playwright |
| FHIR API | `(cd backend/tests/bruno-fhir && bru run --env local --bail)` | Run the collection with Bruno CLI |
| AI and clinical safety | `make quality` | Enforce the FTS evaluation gate with both local models |
| Retrieval comparison | `docker compose exec -T api python -m evals.run_quality --search-mode both --enforce` | Compare search strategies |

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

Run `make build` and `make up-local` to pick up regenerated fixtures. Use the seed in §4 on a fresh disposable database. Public [CMS PDFs](backend/app/integrations/cms.py) go in `dataset/lcd_pdf/` for optional draft import. Review drafts before publication. The worker indexes published editions. Submit requests separately through intake.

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
| `reviewer_notes`, `audit_events`, `api_auth_state` | Case notes by account/role, actor ID/role, action, case, outcome, details, account generation and disabled flag | Trace activity and revoke sessions |
| `patients`, `historical_decisions` | First/last name, birth date, gender and patient-linked service code/name, decision, reason and date | Display history |
| `quality_runs`, `feedback_candidates` | Evaluation time, summary, baseline run and comparison. One candidate per decision, selected/dismissed/accepted status, unique synthetic ID and fixture digest required on acceptance. | Track evaluation changes |

## 8. Documentation

Share only [customer materials](docs/customer/) externally. The remaining engineering and evidence links are for internal review.

| Document | Description |
| --- | --- |
| [Presentation](docs/customer/01-presentation/PolicyLens_Presentation.pdf) · [Business case](docs/customer/02-business/business.md) · [User guide](docs/customer/04-user-guide/PolicyLens_User_Manual.pdf) | Walkthrough and illustrated workflows |
| [AI design](docs/customer/03-architecture/ai-design.md) · [Security](docs/customer/03-architecture/security.md) · [Production proposal](docs/customer/03-architecture/production.md) | Evidence review, privacy and proposed deployment |
| [Architecture and ADRs](internal/design/architecture.md) · [Clinical evidence ADR](internal/adr/0008-clinical-evidence.md) | Design choices and trade-offs |
| [Backend](docs/backend/README.md) · [API reference](internal/engineering/api-endpoints.md) | Implementation and interfaces |
| [Readiness](internal/readiness.md) | Capability matrix, release notes, limitations and residual risks |
| [Release decision](internal/evidence/p0-08-release.md) · [Security checks](internal/evidence/m20-security.md) | Verification and remediation |
| [CI workflow](.github/workflows/release.yml) · [Release evidence](internal/engineering/release-evidence.md) · [Milestones](internal/evidence/milestones.md) | Gates, test reports and blocked runs |
| [Operations](internal/engineering/operations.md) · [Tracing](internal/engineering/phoenix.md) · [Recovery drill](internal/evidence/m24-recovery.json) · [Load results](internal/evidence/m25-load.json) | Monitoring and recovery |
