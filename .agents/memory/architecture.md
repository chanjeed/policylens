# PolicyLens architecture

Five Compose app services drop ALL capabilities and enforce no-new-privileges. Both images remove mount and clear setuid/setgid under /usr. The FAX inbox must be writable by the non-root watcher. See internal/evidence/runtime-hardening.md for local image scope.

Case Copilot reads the current analysis and reuses its checklist, citations and masked candidates. Ordered passage keys reference stored page previews. Only chunks that cannot be reconstructed are saved separately in retrieval_excerpts. Direct policy quotes use policy_text and skip patient passages. Supplemental search uses the exact recorded library edition, including retired editions. Check document_version at request time and revalidate the case and analysis before delivering evidence.

The paginated review queue defaults to ascending case numbers outside Inbox. `make demo` resets 1042–1045 and preserves existing worker submissions for 1046–1051 and the other 38 portal cases. Demo-only reviewer actions follow completed analysis for 1047 and 1048.

Migration 0018_case_numbers assigns cases.number on insertion using the transactional case_number_counter row shared by all providers and channels. The UI uses case_number (PA- plus seven digits). URLs and relationships use UUIDs. Provider retry keys and external IDs are independent. Full replacement backs up and resets the counter, while scoped demo resets preserve it.

System Admin > AI Quality polls GET /api/operations/quality/deepeval. POST requires
confirmation of both server models for a paid Core run. Migration 0016_deepeval_runs
stores job progress and criterion-weighted means separately from quality_runs.
Migration 0017_deepeval_counts adds nullable per-metric counts in 101 integer
percentage bins. The UI sums bins at or above each local threshold (default 50%).
Older runs retain means only. No criterion text or identifiers are stored in counts.
One API process supervises one spawned evaluation at a time. Startup marks interrupted
jobs failed without replay. ops/deepeval.compose.yaml enables the optional API runtime.
The combined image keeps retrieval in the API interpreter and runs each scoring
batch via JSON pipes in /opt/deepeval to isolate incompatible Click versions.

Migration 0014_users seeds seven demo accounts. The API reads roles and provider scope from users on each authenticated request. api_auth_state.account references users.account and retains generation and revocation. Migration 0015_user_credentials adds unique usernames and Argon2id password hashes. With POLICYLENS_DEMO_ACCOUNTS=1, GET /api/demo-usernames lists enabled usernames and POST /api/session accepts a username alone. This permits any local visitor to assume any active role. Explicit passwords are still checked. GET /api/demo-accounts requires an authenticated demo session. Role capabilities stay in backend/app/services/auth.py.

The installed Mac demo uses one Docker Compose project. Make loads optional .artifacts/compose.mk with existing volume and network mappings, Phoenix, and offline MedCPT. scripts/local_compose.py reuses the existing local DB container credentials in memory. Restart rebuilds API and frontend, then recreates API, worker and frontend. Start and restart use an exported OpenAI key or prompt privately before building. Empty input and unattended runs without a key select Ollama. Legacy demo containers remain stopped for rollback.

OpenAI selection in make start and make restart adds ops/deepeval.compose.yaml before building and starting the API. The API uses an isolated evaluation interpreter and defaults to gpt-6-luna for judging. Paid evaluation requires administrator confirmation. Ollama startup omits this overlay.

ADR 9 allows nurses to sign only eligible full approvals on the current document version. The server rechecks eligibility when signing. Physicians retain overrides, denials, partial approvals and high-cost reviews. System approval is a future option only.

Migration 0013_decision_feedback snapshots recommendations at signing. Only confirmed coded decisions create candidates. Physicians review packaged synthetic examples and bind acceptance to a digest. The local --feedback cohort checks accepted IDs and content again at evaluation and import. Administrative feedback counts cover final signatures on current document versions independently of the selected quality run.

The single-process demo API supports systemadmin GET/POST /api/operations/quality/job for in-memory status and background Core or Edge runs with a case limit and BM25. POST /api/operations/quality/job/{job_id}/stop stops after the current case and marks partial summaries with stopped and requested_cases. Clinical and policy search use BM25 with vector similarity and reciprocal rank fusion. OpenAI requires per-run model confirmation. The API uses measure_run and import_report to save summaries atomically. CLI imports support optional baselines. GET /api/operations/quality reads quality_runs (0012_quality_runs) without running inference. Keep raw traces and clinical documents out of the history.

Copilot supports one request-scoped SDK planner with dynamic read tools (POLICYLENS_COPILOT_ENGINE=agents_sdk, default legacy). The SDK returns validated selections only. Existing local services execute queries and recheck session and data versions. POST streaming routes expose progress and a verified result. Preserve private, no-store, no-transform for SSE in the API middleware.

The optional Compose fax profile polls a local synthetic inbox and submits PDFs via the demo session and existing FAX endpoint. The watcher has no database credentials. API acceptance is separate from asynchronous worker completion.

Optional reviewer assignment uses cases.assigned_to (0011_case_assignment). The queue filters before limiting results. Assignment changes compare the previous account atomically and are audited independently of access and decision permissions.

Case overview fetches Member ID and Provider ID via the audited identifiers endpoint for nurses and physicians with view_case_ids. Downloading an original requires the separate physician-only unmask capability.

Copilot matches full names against a per-request snapshot of patients.first_name and patients.last_name for both providers. Directory errors block inference. Free-text names outside this directory can be transmitted. Structured identifier protections remain enabled. Only use synthetic cases.

Patient context joins cases.member_id to patients.id without a case foreign key. Historical decisions reference the directory. Only nurse and physician reviewers see the receipt-time profile and previous decisions. The API computes answers locally after model tool selection. See internal/design/ai-design.md for the opt-in import.

The root React provider keeps Copilot visibility across routes. CaseDetail renders its authorized chat through a portal and passes the previous question. Other views POST to /api/copilot with the last structured query. The model selects a scoped read and composes an extractive response from authorized DB facts. For queue queries the model selects a read tool and supplies a filter delta. The server validates session-signed context for 30 minutes and executes scoped SQL using a fixed reference time. The planner receives the masked question and instructions indicating when prior results are unavailable. Changing account or route clears the displayed conversation.

The optional ops/openai-demo.compose.yaml overlay gives the worker an API secret and outbound network. With demo accounts and OpenAI generation enabled, case assessment and policy extraction use masked text from all PDFs, including new uploads and faxes. File hashes do not gate dispatch. Embeddings, OCR and information request drafts stay local. See internal/engineering/openai-demo.md for usage and rollback. The overlay is for synthetic demos without PHI.

Clinical summary is an extractive overview of the current analysis. The analysis service combines labeled clinical observations with source selections from the existing inference. Only excerpts grounded in masked pages are eligible. Reviewers can open the corresponding masked PDF. Older results use labeled observations without rewriting the analysis.

System Admin opens /operations from the policy library. The dashboard polls GET /api/operations every 30 seconds for aggregate case and job data, lease evidence and Ollama reachability. The frontend uses POLICYLENS_PHOENIX_PORT for a loopback link. Phoenix is optional and separate from dashboard data.

Reviewer notes are append-only case records shared by nurses and physicians. The API masks text before persistence. Notes stay separate from decisions, AI input and outbound notices.

Public, CMS and long policy uploads use deterministic source excerpts and bounded Ollama classification. The draft stores review_summary and categorized criteria until manual editing replaces them with reviewed rules. Publishing still requires confirmation. Case assessment processes all reviewed rules in batches of up to 12 rules and 24 paths. Short synthetic PDFs retain structured extraction.

The optional host monitor samples one local Ollama container using Docker CLI. Independent ollama.resources spans are correlated by time with inference spans. API and worker containers have no Docker socket access.

FastAPI registers feature routers in backend/app/main.py. Role-specific responses live in presenters/. Services under services/cases, services/information_requests, services/analysis and services/policies implement business operations. Shared errors, time helpers and constants live in core/. The worker entry point delegates lease handling, retries, case persistence and audit to workers/. API routes and workers use app.workflows for intake, analysis, sign-off, policy extraction and case Copilot. The workflow owns sequencing and early returns. Services and agent modules provide individual operations and retain previous entry points for compatibility. Database sessions and models live under app.database. Copilot uses app.agents.copilot and shared clients in app.libs.ai. Policy modules now use app.services.policies and app.routers.policies. Management commands use app.cli.policy_seed and app.observability.resource_monitor.

Workers and the API optionally batch OpenTelemetry spans to local Phoenix via POLICYLENS_PHOENIX_ENDPOINT for policy extraction, case analysis, indexing, retrieval and embeddings. The phoenix Compose profile uses temporary storage. Only operational metadata is allowed. Case IDs, queries, vectors, policy text, model I/O and exception details stay out of traces. Audit events remain authoritative.

Copilot uses local Ollama by default. The separate ops/openai-copilot.compose.yaml overlay opts the synthetic demo API into paid Responses calls for routing and selection with a server-side secret. Embeddings remain local. Evidence search ranks masked current analysis pages and version-matched policy passages. Invalid calls and inference outages prompt clarification or retry without local intent matching or automatic replay.

Revision 0008_content_match stores receipt aliases, separate-case decisions and per-submission external references. Portal/FHIR match at intake, FAX after OCR. Provider-scoped matching is serialized on PostgreSQL. Use the canonical receipt for active work and keep merged rows for history.

Compose extends ops/medcpt.compose.yaml for API and worker. make setup provisions pinned checkpoints with scripts/setup_medcpt.py. Both services use the same revision-specific MedCPT index profile and the worker reranks clinical evidence. Outside Compose the Python defaults remain Ollama and reranking off. See internal/design/ai-design.md.

The release profile uses the same retrieval extra and three read-only checkpoints under POLICYLENS_MODEL_DIR. Release evaluation requires completed embedding, reranking and GPT-6 Luna generation on each of 200 synthetic cases. The self-hosted runner supplies the model directory outside the checkout.

Revision 0007_clinical_drafts protects clinical drafts. Intake drafts are optional. Nurses and physicians can issue directly with explicit confirmation. Suggestions use published requirements and current evidence analysis.

Clinical preview uses POST /api/cases/{case_id}/information-requests/compose. The server resolves current suggestion IDs, selects published criteria and checks local Ollama output against allowed wording. No draft is saved or sent during preview.

## Purpose

Operate a synthetic prior-authorization prototype and retain evidence against the capstone brief.

## Technology

- Next.js App Router and TypeScript for the review queue, case details and System Admin policy library.
- M20 local Debian update uses Next.js 16.4.6 and sharp 0.35.6. The standalone UI runs on Debian 12 with Node 22 copied from the build stage. Python 3.12 on Debian 13 uses Poppler and Tesseract. The security gate requires the migrated pgvector database for privacy tests.
- M20 keeps the raw Trivy image reports and applies ops/m20.openvex.json via ops/check_vex.py. Decisions are scoped to a Compose file hash paired with both immutable Docker image IDs, role, Debian package URL and CVE. Unknown and pending findings block promotion. The lockfile is checked separately.
- The frontend uses Geist, Radix UI, Lucide and Sonner. CSS animates the workbench entrance when reduced motion is off. TanStack Table v8 delegates sorting to the queue API. Queue and DeepEval history use server pages of 10, 25 or 50 items. Queue searches use the URL-encoded X-Queue-Search header and the API matches visible values within the authorized scope. React Resizable Panels keeps the review workspace adjustable. Three.js loads only on sign-in with a static SVG fallback.
- FastAPI, SQLAlchemy, Alembic, PostgreSQL and pgvector for intake, evidence, reviews and audit.
- A separate database-backed worker with Tesseract and a local Ollama model adapter.

## Boundaries

- Prototype Copilot and worker generation can retry eligible OpenAI failures through Ollama. The clinical review flag `local_model_fallback` requires manual review. See [fallback behavior](../../internal/engineering/openai-demo.md#failures-and-rollback). The installed demo uses the fallback-1216 images and defaults to local inference when the key prompt is left blank.

- Production design includes a circuit breaker for Copilot and worker model calls. See [production continuity](../../internal/design/production-plan.md#model-circuit-breaker). The prototype has no shared breaker. Thresholds and alternate model approval remain open.

- Provider request forms use POST /api/document-requirements with the plan and service only. The checklist uses the current published catalog and permits a confirmed incomplete submission. File assignments stay in the browser. The worker verifies submitted evidence after receipt.

- The synthetic R4 Claim/$submit endpoint accepts a single preauthorization service from an authorized intake or provider session. Only local Bundle references and embedded PDFs are processed. The existing case workflow records the fhir channel. ClaimResponse acknowledges receipt only.

- Alembic 0004 adds versioned information requests. Intake saves drafts, nurses or physicians release them, and only the assigned provider can respond. Pending cases reject decisions and stale worker results. Replies advance the version and queue analysis atomically. Written replies are for human review.

- The synthetic-only intake FAX preview is off by default. With both demo flags on, the API authorizes and audits each open-case FAX page and uses Poppler to return an unmasked PNG. It grants no original download or attachment access.

- The API owns access checks and decisions. The worker owns analysis and recommends approval or further review.
- The worker sanitizes clinical content before embedding or model calls. Cases and audit are scoped in the backend.
- Evidence is resolved from numbered source paragraphs. Explicit any_of paths belong to versioned policy metadata. Unresolved cited conflicts require review, and recognized document directives are excluded and audited.
- PostgreSQL lexical ranking and local BM25 are benchmark candidates. Use matching inputs and vector retrieval for the comparison.
- The policy_versions table stores PDF originals, pages and human-reviewed definitions. The worker indexes published editions in policy_chunks for Policy Library. Automatic case review and quality evaluation search only patient documents, then send the registered rule, required document names and numbered clinical evidence. Copilot retains its separate policy lookup. New databases start empty. Only explicit evaluation setup uses app.cli.policy_seed --fixtures.
- Case review resolves the immutable library record from the active analysis policy path. Nurses and physicians can read only that edition through the case PDF route, including after retirement. No fallback to a newer edition.
- Reviewer detail compares the saved edition with the published receipt-date match. Optional policy reanalysis validates the document version and candidate under the case lock, advances the document version and queues the existing worker. Decision rules remain unchanged.
- Compose uses loopback, synthetic cases and public or synthetic policies. System Admin has no access to cases. See `internal/design/production-plan.md` and `internal/readiness.md` for proposed production controls and evidence gaps. Customer-facing documents are limited to `docs/customer/`.
