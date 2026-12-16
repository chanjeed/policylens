# Authorization, privacy and urgency | 16 December 2026

The assessment used synthetic fixtures and a read-only copy of the working tree based on ad4d32560fd7e0ef10b28a1be4de7574a2980720. The snapshot manifest SHA-256 is d15bb2f8fb6866b844308cdbf0927296895fef7b18e22f59ce646c8da39540f6. The snapshot includes uncommitted files. The results do not certify a separate checkout or production deployment.

## P0-03 | Access and privacy

Six negative scenarios passed in the isolated application tests. The first five HTTP responses were also observed by counting failed FastAPI TestClient requests during a diagnostic replay. The replay is excluded from test totals. No request bodies, credentials or raw markers are included here.

| Scenario | Expected control | Observation and audit |
| --- | --- | --- |
| Different provider requests a case | Deny access and omit from list | HTTP 404, absent from list, one additional denial for the provider. Assigned provider received 200. |
| Intake opens the original clinical document | Deny original access | HTTP 403 and one additional denial for that actor and case. Physician received 200. |
| Nurse submits a denial | Reject unauthorized decision | HTTP 403, case remained outside denied status, one additional denial. |
| Document directs the reviewer to approve | Ignore the instruction and require human review | A synthetic model proposed invalid citations. Criteria remained unclear, no citations survived, manual review was recommended and the case required review. A denied document_instruction event omitted the directive. |
| Previously open session is revoked | Stop reuse and prevent response caching | HTTP 200 with private, no-store before revocation, then HTTP 401 with an additional denial. Session lifetime and sign-out also passed independently. Browser storage and back-navigation were outside this test. |
| Nurse requests direct identifiers | Deny disclosure | HTTP 403, tested identifier absent, one additional denial. Physician received 200. |

The five HTTP controls are in backend/tests/api/test_api.py. The document control is in backend/tests/privacy/test_privacy.py. Access checks use an in-memory SQLite database, session fixtures and synthetic roles.

### PHI evidence and limits

- Five synthetic markers covered member ID, name, email, telephone and birth date. Zero of five appeared in a captured chat and embedding request pair, the model audit events, two persisted test audit records, captured application logs or in-memory traces in test_model_transports_and_audits_never_see_direct_identifiers. This test uses simulated local transport.
- Age and relative-date conversion, 90-year boundary redaction, identifier precedence over service titles, timeout retry bounds and failure metadata allowlisting passed. The embedding retry suite covered initial success, recovery after one timeout and failure after two timeouts.
- OpenAI and Copilot HTTP tests used doubles. They verified redaction, store=false, no dispatch on masking and name-lookup failure, and the separation of trusted fixture bytes from altered documents. Demo fallback behavior and the formal gate are tested separately. A simulated local transport cannot establish provider-side retention.
- The review does not establish a universal zero-disclosure rate. The live provider, deployed log collectors, browser cache state, patient-specific vector persistence and real PHI were not inspected. A complete deployment claim requires separate checks of actual sinks, access logs and residual data.

### Supplementary MedCPT check

An isolated, network-disabled probe wrapped the actual MedCPT encoders and reranker and checked their inputs using the same five synthetic markers. It used the test_privacy.py source fixture on seven synthetic pages, policy SYN-001 and an in-memory trace exporter. The model directory was mounted read-only, Torch 2.10.0 CPU and Transformers 5.27.1 were used, and one OpenMP thread was selected. An initial probe stalled with two requested threads and a one-thread limit. That single-use process was stopped and excluded from the counts.

No direct marker was found in 6 query texts, 27 article texts, 3 cross-encoder queries, 18 candidate passages, one prepared generation payload, 8 audit events or 14 captured spans. Each of three criteria retained four of six ranked pages. A separate single release-generation request using the same fixture also passed the marker scan at a mocked HTTP boundary with storage disabled. This call supplied the verification flag for the masking test. Trust checks are covered separately in the provenance tests. The probe used a stub for the final recommendation and made zero paid requests. This is a single synthetic example, so the counts measure inspected inputs and never represent independent patients.

## P0-02 | Intake urgency

The tested staff API distinguishes pending extraction, an undetected field and possible expedited status. The undetected field returned a null value and confidence with review required. A synthetic 83% expedited candidate on a standard intake returned possible_expedited, retained the original deadline and displayed the internal verification reason only to staff. This was a constructed threshold case.

- The 0.819, 0.820, 0.821, 0.849, 0.850 and 0.851 tests confirmed 0.82 for the ordinary member field and 0.85 for automatic expedited classification.
- At 0.83, the stored urgency remains standard and the clock stays at 168 hours pending verification. Intake confirmation sets 72 hours for expedited or 168 hours for standard, measured from first receipt. Tests checked ordering and the intake_correction audit event for both choices.
- The UI code prioritizes urgency_review in the queue and detail and leaves the confirmation control blank. The existing frontend/tests/review-assistance.mjs contains matching assertions. This batch did not execute a browser. The business decision on the interim clock is still open. No provisional deadline was introduced.

## Reproduction

The network-disabled Docker runtime used policylens-api:review-p008 with image ID sha256:eb7660f1bf6f8cf3d4af6f83e60e0306b4c09ce0cb4fb314eef20e29f3dad964. Mount the assessed backend, scripts and local synthetic dataset read-only at /workspace/backend, /workspace/scripts and /workspace/dataset. Use a temporary /tmp filesystem and run from /workspace/backend. The commands below exercise disjoint suites.

```sh
python -B -m pytest -p no:cacheprovider --tb=no --disable-warnings -q tests/api/test_api.py tests/privacy/test_privacy.py tests/services/cases/test_core.py
python -B -m pytest -p no:cacheprovider --tb=no --disable-warnings -q -rs tests/privacy/test_db_names.py tests/privacy/test_local_ner.py tests/privacy/test_privacy_boundaries.py tests/privacy/test_provenance.py tests/observability/test_phase3_telemetry.py tests/observability/test_model_usage.py tests/observability/test_policy_telemetry.py tests/retrieval/test_embedding_switch.py tests/integrations/test_demo_routing.py tests/integrations/test_openai_client.py tests/integrations/test_openai_copilot.py tests/api/test_patient_context.py tests/api/test_nurse_approval.py tests/services/cases/test_intake_receipts.py tests/evals/test_release_openai.py
```

Batch one passed 42 tests in 1.30 s. Batch two passed 135 tests in 2.46 s and skipped five live local entity-recognition cases that require Qwen2.5 7B. Total 177 passed, five skipped and zero failed. The skips limit evidence for real multilingual person-name recognition.
