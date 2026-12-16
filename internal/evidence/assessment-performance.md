# Performance and recovery | 16 December 2026

**Decision.** The isolated PostgreSQL API accepted all 48 synthetic submissions. Current end-to-end extraction, analysis and live Copilot service levels remain unverified. The evidence below separates current measurements from older full-pipeline results.

## Current snapshot and method

The working copy included changes beyond ad4d325. The SHA-256 of its source checksum manifest was `d15bb2f8fb6866b844308cdbf0927296895fef7b18e22f59ce646c8da39540f6`. Tests mounted the captured backend, scripts and ops directories read-only over the existing ARM64 API image `eb7660f1bf6f8cf3d4af6f83e60e0306b4c09ce0cb4fb314eef20e29f3dad964`. Docker provided an isolated loopback network and temporary memory-backed storage. No ports were published. No paid inference or live service changes occurred. Other assessment work shared the host.

One Uvicorn process used the migrated PostgreSQL 16 pgvector database. [The existing load test](../../ops/load.py) submitted synthetic JSON with zero attachment pages and one expedited request per four submissions. The timer covers the intake POST after login. Nearest-rank P95 includes successful responses only. Each group ran once. Worker processing, queue delay and user-interface rendering are outside these measurements.

| Database | Requests | Concurrency | Accepted | HTTP 503 | Receipt P95 | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PostgreSQL | 12 | 1 | 12 | 0 | 13 ms | 106 ms |
| PostgreSQL | 12 | 2 | 12 | 0 | 35 ms | 135 ms |
| PostgreSQL | 24 | 8 | 24 | 0 | 60 ms | 177 ms |
| SQLite | 12 | 1 | 12 | 0 | 9 ms | 67 ms |
| SQLite | 12 | 2 | 7 | 5 | 8 ms | 44 ms |
| SQLite | 24 | 8 | 4 | 20 | 26 ms | 77 ms |

The isolated SQLite comparison lost 25 of 36 concurrent requests. Write contention is plausible. The [API error handler](../../backend/app/main.py) maps SQLAlchemy errors to 503, so these results cannot identify the specific database exception. Treat concurrent SQLite intake as unresolved. The PostgreSQL sample does not establish sustained capacity or availability.

## Recovery drill and short incident review

- **Fault and detection.** In [the isolated OCR drill](../../ops/check_ocr_outage.py), only the short-lived worker process lost access to Tesseract through its PATH. Two two-page image faxes, one standard and one expedited, each exhausted four attempts. Three scheduled retries preceded a failure in each audit trail. PostgreSQL retained the original receipt, version 1 and the 168-hour and 72-hour deadlines. Both cases required review, neither received an analysis, and the API remained healthy.
- **Containment and restart.** The worker process exited, restoring normal tool availability for subsequent processes. The existing retry CLI accepted both specified case IDs. Health, receipt, replay, case access and deadline smoke checks passed after requeue and after the load groups. Ten privacy and quality-report regression tests passed in 0.23 s. The test did not run the two requeued cases through paid generation. A separate restored-tool check passed 18 of 18 labelled fields on three synthetic covers with zero errors and 1.087 s extraction P95.
- **Additional checks.** Eighteen isolated regression cases passed in 0.95 s, covering retry access and version guards, lease fencing, deadline priority, failure metadata, outage display and a 200-page policy with simulated classification. The policy test is functional evidence only. The SQLite outage drill stopped at the receipt timestamp equality assertion after eight attempts across two cases. A timezone representation difference is possible and remains unconfirmed.
- **Follow-up.** Operations should alert on exhausted OCR retries, confirm worker readiness with a synthetic cover, reconcile every affected case against its original deadline, then verify signed-off recovery and rollback separately. Clinical safety and privacy owners should repeat quality and leakage checks on the restored deployment.

## Targets and historical context

The [M25 timing record](m25-timed.json) used an older m20b2 build, a single consumer, two-page raster PDFs and one excluded warm-up. Each group included 20 requests. At concurrency 1 and 2, queue P95 was 0.929 s and 47.393 s. The corresponding OCR-read P95 was 3.536 s and 3.705 s. These older measurements do not establish current service levels.

| Target | Available evidence | Limitation |
| --- | --- | --- |
| Receipt through extraction within 120 s | Historical P95 of 4.459 s and 50.852 s | Current standalone OCR excludes receipt and queue. No 60-page or 200-page clinical load measurement. |
| Receipt through analysis within 300 s | Historical P95 of 47.568 s and 95.272 s | Current load probe had no attachments or active consumer. The [timed pipeline script](../../scripts/check_pipeline_load.py) expects only embedding and generation audit stages. The current MedCPT path adds reranking. |
| Live Copilot P95 within 8 s | Historical saved-result P95 of 0.009 s and 0.010 s | Live generation latency remains unmeasured in this run. |
| Rollback within 15 min | [Prior OCR outage](m23-ocr-outage.json) and [prior reprocessing](m24-ocr-recovery.json) document both jobs completed in deadline order in 120.645 s after requeue, zero failures left | No application or database version rollback was timed. |
| 99.9% availability | Health and intake checks succeeded during the bounded PostgreSQL drill | No production observation window or failover test. |

## Reproduction

Use a new disposable project named `policylens-load-*` with isolated loopback, synthetic accounts, a fresh temporary database and no background worker. Run `python -m alembic upgrade head` from the backend and serve `app.main:app` on loopback port 8000. Run the OCR drill on the idle database before load, then invoke `python -m app.worker --retry-failed` with only the two IDs returned by the drill. The existing smoke and load commands run from the project root.

```sh
python ops/smoke.py --intake
python ops/load.py --confirm-isolated-project --requests 12 --concurrency 1
python ops/load.py --confirm-isolated-project --requests 12 --concurrency 2
python ops/load.py --confirm-isolated-project --requests 24 --concurrency 8
python ops/smoke.py --intake
```

Run these commands from the backend for the drill and independent checks. Keep the drill first on an empty database. The tests use isolated fixtures.

```sh
python - --confirm-isolated-project < ../ops/check_ocr_outage.py
python -m evals.run_extraction --enforce
python -m pytest -q tests/privacy/test_privacy.py tests/evals/test_quality_report.py
python -m pytest -q tests/services/analysis/test_analysis_retry.py \
  tests/services/cases/test_core.py::test_worker_selects_deadline_priority_and_rejects_expired_lease_writer \
  tests/services/cases/test_core.py::test_explicit_recovery_requeues_only_current_open_failed_jobs \
  tests/services/cases/test_core.py::test_model_audit_keeps_only_allowed_metadata_when_analysis_fails \
  tests/test_operations.py::test_admin_only_and_outage \
  tests/services/policies/test_policy_mvp.py::test_long_policy_retains_failed_batch_and_publishes_only_reviewed_rules
```
