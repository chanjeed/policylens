# Production sizing and advanced feature coverage

The [assignment](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=5) permits design evidence for scaling and Requirement 2. This review covers the working copy based on `ad4d325`. The [README](../../README.md) describes how to run the prototype. The [earlier readiness report](../readiness.md) records an older gate status. [Release evidence](p0-08-release.md) establishes staging success for `00c35e8` only. Source and test links below identify verification paths. This review did not rerun those tests.

## Boundaries and failure paths

~~~text
Prototype • synthetic data
Authorized browser → Next.js proxy → FastAPI → PostgreSQL originals, cases and jobs
   plaintext display                  ↑              ↓ plaintext
   manual review ← queue and deadlines ← OCR worker → masking
                                                      ↓ selected context
                                   validated citations ← configured model
                                      unavailable → human review

Production proposal • two zones
Partner → authenticated ingress → private API ↔ HA PostgreSQL and job ledger
            retry on no receipt       ↕                   ↓
Reviewer ↔ authorized display    encrypted blobs → isolated OCR and masking
    ↑                              plaintext allowed only in protected processing
    └─ manual work queue ← validation ← private model ← masked excerpts only
       on timeout or bad evidence       no storage credentials
~~~

Keep identifiable records inside the payer boundary. Require TLS, managed encryption keys, role and case checks on each read, restricted backup access and audit of original views. Prefer private inference for control of egress, retention and keys. It requires dedicated capacity and operations. A managed alternative needs an approved BAA, endpoint controls and retention review before handling PHI. Masking reduces exposure and cannot guarantee de-identification. Block uncertain payloads. Keep raw text and prompts out of telemetry.

Acknowledge after durable document and job registration. Reconcile staged blobs against hashes and replay by partner receipt and document version. Preserve the first receipt and due time across retries. On OCR or model outage, expose originals for manual review, page on queue age and deadline risk, then replay earliest due first. Intake staff verify uncertain urgency. Track expedited 72 hours and standard seven calendar days without pausing the clock. Physicians own denials and partial approvals, with specific reasons. Apply the [nurse approval restrictions](../adr/0009-nurse-approval.md) and independent countersignature where required. AI cannot sign.

## Capacity assumptions and checks

[Page 3](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3) gives 20,000 requests per day and a threefold Monday peak. The table divides arrivals by active hours and assumes every page needs OCR. The 60-page mix is an example. The 200-page case is a stress bound.

| Intake window | Normal requests/s | Peak requests/s | Peak pages/s at 60 | Peak pages/s at 200 |
| --- | ---: | ---: | ---: | ---: |
| 24 hours | 0.231 | 0.694 | 41.7 | 138.9 |
| 8 hours | 0.694 | 2.083 | 125.0 | 416.7 |

- **Workers.** [Historical M25](m25-timed.json) used one consumer and two raster pages. In 20 serial requests, p95 PDF read plus OCR took 3.536 s and generation took 41.851 s. Use these as illustrative service allowances. At 70% utilization, round up peak units/s × seconds/unit ÷ 0.70. The eight-hour peak implies 316 or 1,053 simultaneous page slots at 1.768 s/page and 125 generation slots at one generation per request. Scale the latter by calls per case. These are sensitivity calculations. Hardware, batching, embedding, reranking, retry rates and real service distributions need measurement.
- **Latency.** Serial OCR for 200 pages would take 353.6 s under that assumption. Four parallel page lanes with ordered reassembly leave 31.6 s of the 120 s extraction target for queueing and other work. Measure end-to-end p95 extraction and analysis from receipt, including the 300 s analysis limit. With concurrency two, historical queue p95 alone reached 47.393 s. Reserve interactive capacity separately. One chat per minute from 800 reviewers gives 13.33 requests/s or about 107 requests over the 8 s p95 target window. Test synchronized bursts and real model responses. The recorded 0.010 s saved lookup cannot establish chat performance.
- **Database.** One read per reviewer per 10 s gives 80 reads/s and eight mean occupied sessions at 100 ms each. An example pool cap is eight API replicas × four connections plus eight worker processes × four plus 16 reserved for failover and operations, totaling 80. Release sessions during OCR and inference. Test wait time, locks and query plans with 4M indexed member IDs, 50k open cases paginated by authorization scope, status, deadline and ID, and 500 policies filtered by service, line and effective version.
- **Storage.** The [300 synthetic packets](../../dataset/fax_packets/packets/manifest.jsonl) contain 181,433,275 bytes across 600 pages. At 302,389 bytes/page × 20,000 requests/day, 60 pages require about 363 GB/day or 132 TB/year and 200 pages require 1.21 TB/day or 441 TB/year. These decimal figures assume 365 normal days. Add peak days, replicas, retention, OCR, versions, indexes and backups separately.
- **Availability.** A 99.9% target allows 43.2 minutes of downtime per 30 days. Size each surviving zone for peak intake, replicate synchronously and rehearse point-in-time restore with receipt reconciliation. One hour down at 7,500 requests/hour yields 7,500 pending. At twice peak capacity with continuing peak arrivals, catch-up takes another hour. [M24](m24-ocr-recovery.json) recovered two jobs in 120.645 s. Separately drill a traffic switch to the previous verified image, policy and model set with compatible schemas and health checks within 15 minutes. Production failover and rollback remain unproven.
- **Trace and cost.** Join opaque case, document version, attempt, stage and release IDs to timings, policy version, masking outcome, citation checks, reviewer actions and signed outcome. Sum each attempt’s input and output tokens × versioned unit prices, plus OCR page, retrieval, compute and storage charges. Reconcile aggregates to invoices and monitor oldest due case, failures, spend and latency per stage.

[Architecture decisions](../design/architecture.md) document the tradeoffs. A shared core avoids distributed transactions but couples releases. A PostgreSQL queue keeps intake atomic but competes with reads. An external broker would need an outbox. In-database search simplifies version consistency but shares capacity with case traffic. Bounded Python control limits autonomous tool use at the cost of flexibility. Local OCR keeps plaintext private but requires capacity and confidence review. [Clinical retrieval](../adr/0008-clinical-evidence.md) documents evidence selection.

## Requirement 2 coverage

[Pages 1–2](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=1) list 13 capabilities. **Built** applies to the named synthetic path. **Partial** marks narrower functionality. **Stub** marks a simulated boundary. **Design** describes proposed behavior. The final column gives checks, including outstanding acceptance tests.

| Capability | Status and authorized input → output | Failure handling and verification |
| --- | --- | --- |
| 1. Multi-agent workflow | **Design** for [five roles](../design/ai-design.md#proposed-multi-agent-design-for-policylens). The [current worker](../../backend/app/workflows/case_analysis.py) runs a staged analysis. Intake, clinical summary, policy matching and decision support would pass validated case-scoped results. Provider drafting runs on request. | Reject stale handoffs and route to reviewers. Verify role isolation, provenance and handoff completion. |
| 2. Agent clarification | **Design**. Policy asks clinical once for same-version evidence on an unclear criterion. Return citations and contradictions. | Escalate unresolved or failed queries. Compare resolution and false certainty against adjudicated examples. |
| 3. Letters | **Partial**, external delivery **stub**. [Missing information](../../backend/app/services/information_requests/commands.py) supports saved drafts and authorized issue. Approval notices and physician denial rationale would derive from signed evidence. | Hold on missing signature, reason or citation. Check [draft behavior](../../backend/tests/services/information_requests/test_request_draft.py), correspondence fidelity and duplicate issue. |
| 4. Provider portal | **Built** for synthetic provider-owned status and responses. Delegated identity **stub**. | Deny foreign case access. Check [portal flow](../../frontend/tests/provider-portal.mjs), cross-provider 404 and plain-language comprehension. |
| 5. Appeals | **Design**. An independent reviewer compares a frozen signed record with new evidence and receives a cited change report. | Preserve original on failure. Test unchanged history, missing documents and correct evidence attribution. |
| 6. Provider patterns | **Design**. Authorized analysts aggregate [history](../../dataset/historical_decisions/README.md) by provider and service for human gold-card review. | Suppress sparse groups. Verify denominators, case mix and stability across periods. |
| 7. HL7 FHIR | **Partial**. The [R4 adapter](../../backend/app/integrations/fhir.py) accepts synthetic Claim bundles and returns a ClaimResponse receipt. SMART authorization, payer profile conformance and status inquiry remain open. | Reject invalid submissions and deduplicate retries. Check [submission](../../frontend/tests/fhir.mjs) and separately test payer interoperability. |
| 8. Evaluation framework | **Partial**. Evaluators compare [extraction](../../backend/evals/run_extraction.py), [criteria and citations](../../backend/evals/run_quality.py) to synthetic labels and run [privacy checks](../../backend/tests/privacy/test_privacy.py). | Block invalid or unsupported results. Validate 90% extraction and 80% clinician agreement independently. Measure semantic citation support and leakage across sinks. Synthetic agreement cannot establish clinician agreement. |
| 9. LLM judge | **Design**. Evaluators submit blinded masked summaries and letters for grounding and clarity scores. | Abstain on invalid output. Compare with clinician ratings and measure disagreement. Keep scores outside decisions. |
| 10. Fairness | **Design**. Restricted analysts compare recommendation rates by age, gender and region with missing groups and uncertainty intervals. | Suppress sparse cells. Review adjusted and unadjusted gaps with humans before drawing conclusions. |
| 11. Token use | **Built** for [criterion-level retrieval](../../backend/app/services/analysis/retrieval.py). The reviewed MedCPT profile reranks six candidate passages to four for masked context. | Flag insufficient evidence for manual review. Check citation recall, tokens and cost at 60 and 200 pages. |
| 12. Feedback | **Partial**. Authorized signed corrections can supply reviewed regression examples separate from Core. | Reject unauthorized changes. Check [feedback](../../backend/tests/api/test_feedback.py), provenance and holdout isolation. No automatic retraining. |
| 13. Operations | **Partial**. [Admin metrics](../../backend/app/services/operations.py) cover 24-hour volume, deadline risk and analysis processing. | Check [access and counts](../../backend/tests/test_operations.py). Mark missing results unavailable. Add receipt-to-signature time, approvals per final decision and overrides per eligible signed recommendation. |
