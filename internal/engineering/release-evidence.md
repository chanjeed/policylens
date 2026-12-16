# PolicyLens release verification and operational evidence

Use an isolated environment with synthetic data. Base the release decision on CI results, evaluation metrics and recovery records. Track each requirement in the [implementation milestones](../evidence/milestones.md).

## CI promotion criteria

From the repository root, use Python 3.9+ and Git. Remote commands also require GitHub CLI authenticated for the GitHub host of `origin`.

1. Run `make version`, then choose one of `make version-patch`, `make version-minor`, `make version-major` or `make version-set VERSION=1.2.3`. Each update synchronizes both packages. Run `make version-check` and `make release-check` before review. The latter checks release file presence and Git whitespace errors too.
2. Merge through review and update the clean local default branch to match origin. Run `make release-verify`. Enter `VERIFY USD 4.60` only when authorized for the paid evaluation. Monitor the current commit with `make release-status`.
3. Run `make release` after the latest verification succeeds. Check the repository, commit and version before typing `PUBLISH v1.2.3` (substitute the displayed tag). GitHub CLI creates the release with generated notes and the verified manifest attached. The publication workflow compares the existing asset. Investigate any partial draft before retrying.
4. Retrieve the asset with `make release-download VERSION=1.2.3` under `.artifacts/releases/v1.2.3/`. The Make commands use v-prefixed tags.

Edit the root `manifest.json`, run `python3 scripts/app_version.py --sync` and commit the version files together. CI checks the versions before building. Each build saves `.artifacts/release/release-manifest.json` in the `application-images` artifact for three days.

Run normal verification on the default branch with `failed_gate=none`. After staging succeeds, CI retains `verified-release-manifest` for the repository's default artifact lifetime. Before it expires, publish a GitHub Release for that exact commit using a tag such as `v0.1.0` or `0.1.0` matching the manifest. The [attachment workflow](../../.github/workflows/release-manifest.yml) uses the latest successful verification for that commit. Check that the workflow succeeded after publication. Release assets persist independently of Actions retention.

The release must allow asset uploads after publication. Publishing with the Actions `GITHUB_TOKEN` does not trigger another workflow. If verification was missing, complete it and rerun the attachment job. An identical asset is accepted. A different asset fails the job and requires manual review.

The manifest records the checkout commit, UTC build completion time, Alembic source head and Docker image ID digests (without the `sha256:` prefix). The `files` map contains SHA-256 hashes of tracked checkout files in [SOURCES](../../ops/release_manifest.py), including build inputs and operational scripts. Generated artifacts are excluded. A build manifest alone does not establish that the release gates passed.

Start `PolicyLens release verification` manually. Save the API and frontend image IDs. Evaluate functionality, security, and clinical safety and AI quality independently. Only after all three gates pass, start those same image IDs in isolated staging and check the UI, API, synthetic submissions, resubmissions and deadline display.

| Gate | Evidence |
| --- | --- |
| Functionality | Synthetic fixture referential integrity, case and deadline API tests, review workflow, UI and API proxy smoke tests |
| Security | Bandit static analysis, image and frontend vulnerability scans with a local Trivy database, Gitleaks scan, PHI and access regression tests |
| Clinical safety and AI quality | Tesseract extraction evaluation, criterion agreement and citations across 200 synthetic cases, prohibited recommendation checks, review safety tests |

Builds require cached base images including dependencies and a BuildKit cache. Runs require local PostgreSQL/pgvector and Ollama images, preloaded `qwen2.5:7b` and `all-minilm`, Bandit, Trivy with a local database, and Gitleaks. If an administrator provisions an isolated ephemeral runner, select it with the repository variable `POLICYLENS_ISOLATED_RUNNER_LABEL`. Missing prerequisites fail the gates. Record the local scanner database version and update date. Runner prerequisites remain unconfirmed in this workspace, so CI blocking and promotion remain unverified.

Before starting the clinical gate, load the models into the isolated runner's Compose volume `policylens-clinical_modeldata`. The job discards project volumes on completion. Provision the environment before each run if reusing a runner.

### Evidence that each gate blocks promotion

1. Pass a baseline run with `failed_gate=none` on the prepared runner.
2. Run once each with `functional`, `security` and `clinical`. Verify that the fixed synthetic control fails the selected gate. Check the run page for independent results from the other gates and a skipped promotion job.
3. Run again with `failed_gate=none`. Verify that all three gates pass and inspect the staging smoke results. Save each run URL, commit, image IDs, gate exit codes, tests and evaluation reports.

Keep local synthetic control results separate from CI promotion evidence. `exit-code.txt` records gate status and `control.txt` records the fixed control result. Record missing models, data and scanners as separate causes of failure.

The security check starts the database with explicit `-f compose.yaml`. Reusing a project name with custom network overrides may cause Compose to rebuild networks and disconnect active clients. Use a dedicated project name, the standard configuration and an empty database isolated from any demo. After an interruption, check for both `exit-code.txt` and the current run's `control.txt`. Previous results move to `.artifacts/evidence/previous-<gate>.*`.

## Recovery drill

Use one worker in a synthetic-only `policylens-drill-*` Compose project. The drill stops services. Confirm the target project before running `python3 ops/drill.py --confirm-isolated-project`.

1. While the worker is stopped, submit a standard request followed by an expedited one. Check API health, intake, deadlines and both pending states.
2. After recovery, verify that the expedited request finishes first and that both cases use the latest document versions. The script returns an error on failure or timeout.
3. Rerun `python3 ops/smoke.py --frontend --intake`, the clinical safety and AI quality gate, and PHI and access regression tests. Document outage detection, affected case count, containment, recovery time, revalidation and outstanding work in the incident report.

## Small-scale load check

In a synthetic-only `policylens-load-*` project, run `python3 ops/load.py --confirm-isolated-project --requests 12 --concurrency 2` for normal traffic and `python3 ops/load.py --confirm-isolated-project --requests 24 --concurrency 8` for a burst. Save intake counts, failures, submission conditions, throughput and intake P95. This measures intake without attachments. Report OCR, AI and chat timings separately. Include test conditions with any results at production user, request and page volumes.

## Evaluator-provided seed pack

Record the version and source on receipt. Assess scope and PHI impact. Keep the root cause, patch diff, added regression tests and independent verification from a separate environment. The seed pack has yet to arrive.
