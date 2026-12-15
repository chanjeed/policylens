# PolicyLens

PolicyLens is a prior-authorization prototype for synthetic cases. Reviewers use a deadline queue and a case workspace. System administrators manage public and synthetic policies in a separate library. FAX and portal submissions feed the same case model. The worker extracts evidence and suggests approval or clinical review. A physician records the final decision.

[Business design](docs/business-design.md) · [Architecture and decisions](docs/architecture.md) · [API endpoints (日本語)](docs/api-endpoints.md) · [RAG guide (日本語)](docs/rag.md) · [Milestones and evidence](docs/milestones.md) · [Readiness and risk](docs/readiness.md) · [Dataset](dataset/README.md)

Policy definitions extend the assignment schema with optional `service_type` metadata.
Reviewers can correct or clear the suggested category before saving. An empty string
means unspecified. Service codes remain required. A search with an explicit type
still requires a matching type, so it excludes unclassified policies.

## Run locally

Run `make` from the repository root to list shortcuts for the base Ollama stack.
Export `POLICYLENS_DB_PASSWORD` as described below, reusing the original password for an existing database.

~~~sh
make setup       # First run only. Builds images and downloads models.
make up          # Start or resume the local demo at http://localhost:3000
make ps          # Check service status
make demo-files  # Prepare .artifacts/demo for the review flow
make stop        # Stop services including the fax watcher, keeping data
~~~

While the stack is running, use `make logs` to follow logs and `make smoke` to create
a synthetic request and check both models. Run `make test` for backend pytest and
frontend typecheck and build (requires local pnpm and installed frontend dependencies).
After source changes, run `make build && make up` to refresh the containers.

The base stack uses Ollama. The [OpenAI demo setup and rollback](docs/openai-demo.md) describes separate opt-ins for paid Copilot conversations on synthetic data and worker generation on verified fixtures. Keep Ollama running for local embeddings.

For local tracing of policy extraction, case analysis, retrieval, embeddings and Ollama retries, see the [Phoenix guide (日本語)](docs/phoenix.md). It also covers CPU, memory and token throughput. Tracing is off by default.

For queue health, recent analysis outcomes and deadline risk, open **System Admin → Policy library → Operations**. See the [dashboard guide (日本語)](docs/operations.md) for metric definitions and recovery checks.

For evaluation history and physician feedback, apply migrations through `0013_decision_feedback` and open **Operations → AI Quality**. [Import baseline and candidate reports](backend/evals/README.md#compare-runs-in-operations) to see the safety gate and comparison warnings. Physicians can classify a final signature and review a matching fictional example. [Evaluate accepted examples locally](backend/evals/README.md#evaluate-reviewed-feedback-separately) separately from the fixed 200 cases.

Use Python 3, Bash, OpenSSL and Docker Compose v2. The local check used Docker Desktop with 12 GB allocated and one active 7B model. If Ollama reports insufficient free memory, unload idle models in other test projects before retrying. The check reused cached model weights with a fresh database.

Use Docker with Compose, and work from the repository root. Building the images and provisioning the model weights require access to the configured package and image registries. Once those dependencies are available locally, run:

~~~sh
export POLICYLENS_DB_PASSWORD="$(openssl rand -hex 24)"
docker compose build api frontend
docker compose pull db ollama
docker compose up --pull never -d ollama
docker compose exec -T ollama ollama pull qwen2.5:7b
docker compose exec -T ollama ollama pull all-minilm
docker compose up --no-build --pull never -d api worker frontend
bash ops/check_stack.sh
~~~

Run these commands in the same shell. Generate the password only when initializing a fresh database volume. On subsequent starts, supply the same password from your local secret manager. The last step requires Python 3 on the host, creates a synthetic request, checks the UI proxy and database, and calls both models from the worker. For occupied ports, export `POLICYLENS_UI_PORT` and `POLICYLENS_API_PORT` before starting Compose.

The model checks expect the weights to be provisioned on the local Ollama service. The workbench is at http://localhost:3000 and OpenAPI at http://localhost:8000/docs. The database has no host port in Compose. Compose enables passwordless synthetic demo accounts, with the browser and API bound to loopback. Keep this profile local and use only synthetic or public data. The database password is an ephemeral shell variable. The API uses a process-local session signing key unless a sufficiently long signing secret is provided. A restart invalidates those sessions.

## Simulate incoming faxes

Use only synthetic PDFs. After building the current API image and starting the stack above, run the following from the repository root. The optional watcher uses the existing intake demo account and submits standard-priority requests for `provider-demo` (override with `FAX_PROVIDER_ID`). Run one watcher per inbox. Each new case can trigger worker analysis.

~~~sh
make fax-demo  # Start the watcher and queue 3 synthetic PDFs, 30 seconds apart
make fax-logs  # Follow uploads in another terminal. Ctrl-C exits the log view.
~~~

Use `make fax-up` for monitoring alone and `make fax-stop` to stop only the watcher.
With the watcher running, use `make fax-send FAX_COUNT=1` for a single arrival.
Both `fax-demo` and `fax-send` accept overrides such as `FAX_COUNT=5 FAX_INTERVAL=0` for a batch.

The simulator copies from the local `dataset/fax_packets/packets` directory. Use `--source DIR` for another synthetic sample or `--interval 0` for a batch. For manual delivery, finish writing a temporary file before renaming it to a unique `.pdf` name in `incoming`. The watcher polls every five seconds and recovers files left in `processing` on restart. Check `processed` for API acceptance and the workbench for subsequent OCR and analysis. Resending identical bytes for the same provider and priority returns the original case. Inspect `error` after failures and copy corrected PDFs back under fresh names.

Stop with `docker compose --profile fax stop fax-watcher`. Local files persist until you clear them. For a single pass without Docker monitoring, stop the watcher and run `python3 scripts/fax_watcher.py --root .artifacts/fax --once` against the local demo API (default `http://127.0.0.1:8000`). The standalone watcher requires Unix file locking (Linux or macOS). The simulator requires hard links in the inbox. Transient upload errors get up to three retries.

## Manage policies

Choose **System Admin** to open **Policy library**. This demo role cannot access cases. Use **Upload policy** for a public or synthetic PDF, check the proposed rules against every relevant page, complete the metadata, and save. **Test search** works on drafts. Confirm the review before **Publish**. The next analysis uses the published catalog. No image rebuild is needed for uploads.

Compose applies Alembic migrations. Outside Compose, run `python -m alembic upgrade head` from `backend/` before starting the API and worker. A fresh database starts empty. Existing editions and case results survive the upgrade. Check the PDF, page references and required records before publishing. The worker builds a separate pgvector index for each published edition, including previously published versions. **Test search** shows **Hybrid · saved index** when it uses the saved embeddings. See the [library guide](docs/rag.md#方針ライブラリの管理).

The policy detail response includes `index_status`. Analysis results record `policy_search` as `indexed` or `on_demand` when policy passages were retrieved. Patient embeddings remain transient.

## Reproduce the review flow

Only for a disposable evaluation database, run `docker compose run --rm --no-deps migrate python -m app.cli.policy_seed --fixtures` after migration to publish 20 labelled synthetic editions and stage up to 10 matching local Medicare PDFs as drafts. This opt-in command uses the test manifest. Skip it to evaluate extraction from PDFs alone.

1. Prepare the image-only FAX and matching portal JSON from the tracked fixtures. Run once with a fresh output directory.

   ~~~sh
   docker compose exec -T api python /workspace/scripts/verify_fixtures.py
   docker compose exec -T api python /workspace/scripts/prepare_demo.py --output /tmp/m26-demo
   mkdir -p .artifacts
   docker compose cp api:/tmp/m26-demo .artifacts/demo
   ~~~

2. As **Provider**, submit `fax.pdf` with expedited urgency. Use **Import JSON (test)** to submit `portal.json` from the same account. Replaying that JSON keeps its case ID, receipt time and deadline. The FAX and JSON may initially receive different IDs. After OCR, open the newer case as **Intake** and look for **Possible duplicate**. Compare both submissions. For this matching synthetic pair, choose **Merge cases** and confirm. Check that both case links resolve to the same case with the original receipt time and 72-hour deadline. A shared reference alone is insufficient to merge cases.
3. Switch to **Nurse** and open the case. After the worker runs, compare the checklist and citation with the relevant source page. The default demo variant lacks a supporting document. Ask the copilot what is missing and ask which expedited requests are at risk.
4. In **Reviewer Notes**, add a handoff such as “Please check the treatment dates on page 3.” Switch to **Physician**, reopen the same case and verify the author, role and time. Add a follow-up to clarify or correct an earlier note. Notes are append-only and stay out of AI input and outbound notices.
5. As **Physician**, reveal identifiers or record a final decision where entitled. Enter the decision reason separately. The review flow validates roles, reasons, document versions and any required second signature. Synthetic practice cases with alternate results can be generated with `--variant A` or `--variant B` into a separate output directory.

A **Nurse** may explicitly approve an eligible request after reviewing all citations. Check the reason shown if approval is unavailable. Overrides, denials, partial approvals and high-cost sign-offs require a physician. [ADR 9](docs/adr/0009-nurse-approval.md) describes the checks and the future option of automated approval.

Provider scope is enforced by the API. The demo has a second provider and a second physician account for controlled access and second-review checks. The clinical deficiency text is a draft. Eligibility and outbound notice delivery are simulated, and the FAX interface is a PDF upload.

## Backend layout

For a client walkthrough, open the [Japanese backend guide](docs/backend/README.md) or jump from a [question to the relevant code and regression test](docs/backend/client-qa.md).

The API and worker still start with `app.main:app` and `python -m app.worker`. From `backend/`, use `python -m app.cli.policy_seed --help` and `python -m app.observability.resource_monitor --help` for the relocated management commands.

API routes live in `app/routers/`, input contracts in `app/schemas/`, and response formatting in `app/presenters/`. Start in [app/workflows](backend/app/workflows) for intake, analysis, reviewer sign-off, policy extraction and case Copilot. Each workflow sequences the steps and handles branches. Domain rules live in `app.services`, and Copilot tools live in `app.agents.copilot`. Existing service imports remain available. Database models and sessions live under `app.database`. Tests follow the same feature groups.

## Implementation and verification

- Application contracts are available through OpenAPI. The intake adapter accepts a portal payload with an external case reference and optional inline base64 PDF documents. Internally, cases have persistent submissions and documents, UTC deadlines, immutable document-version analyses, reviewer sign-offs and an audit trail. Outcome is separate from the AI recommendation. Clinical artifacts remain in the protected application database in the prototype.
- `python scripts/verify_fixtures.py` independently checks the bundled synthetic policy and evaluation documents. The full cohort and public source downloads stay in the local workspace. Their regeneration and join checks are documented in the dataset index.
- Run `docker compose exec -T api python -m pytest -q` for the backend tests. Run `pnpm typecheck` and `pnpm build` in `frontend/` for the workbench checks.
- With both local models installed, run `docker compose exec -T api python -m evals.run_quality --search-mode fts --enforce` for the quality gate. Use `--search-mode both` to compare lexical strategies under the same embedding and retrieval protocol.
- The prototype uses a fixed Python workflow. Final authorization, identity management, trust boundaries, high availability, and deployment targets are described in the architecture and release evidence documents. The synthetic evaluation labels do not represent clinical sign-off.
