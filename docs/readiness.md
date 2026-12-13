# PolicyLens readiness and residual risk

This release candidate is evaluated using public and synthetic fixtures. The [milestone record](milestones.md) describes the checks with evidence. The [release evidence instructions](release-evidence.md) describe the checks to run on a provisioned environment.

## Capability scope

**Release decision — blocked.** Use synthetic data on loopback only. The assessment pack is missing (M16) and hosted CI and staging remain deferred (M19–22). M20 passed locally for the two reviewed configurations only. For reproduction, use the [setup and demo](../README.md), [checks by milestone](milestones.md) and [release procedure](release-evidence.md).

| Capability | Prototype implementation | Production additions |
| --- | --- | --- |
| Intake and deduplication (Built) | FAX upload, portal JSON, original storage, submission identity and UTC deadlines | Authenticate channel gateways, map FHIR PA requests to the intake contract, validate payer profiles and perform delivery reconciliation |
| Review queue and decisions (Built) | Role-scoped workbench, immutable document versions, controlled physician decisions and second review | Entra ID and assignment entitlements, approval policy owner, licensed reviewer validation, correspondence and review operations |
| Model processing (Built) | Tesseract and local Ollama, scoped analysis, constrained recommendations and checked citations | Validated model and embedding versions, production PHI controls, secure hosting review and clinical validation |
| Search (Built) | PostgreSQL FTS plus pgvector and a comparable BM25 path | Repeat the synthetic comparison on independent cases under peak load, publish versioned indexes, add migration and rollback procedures |
| Integrations (Stubbed) | FAX server, provider credential verification, eligibility and letter delivery are simulated | Connect to authoritative systems and exercise failure handling, delivery confirmation and contract tests |
| Provider access (Partial) | Scoped case status API | Delegated provider access, notifications and a dedicated portal |
| Advanced workflows (Design only) | Designed only | Reviewer-approved letter drafts and appeals, eligible provider analytics and gold-carding, override feedback, fairness evaluation across cohorts and dashboards |
| Multi-agent experiments (Design only) | Designed only | Compare additional orchestration against the single workflow using acceptance, latency, safety and cost data |
| Masking and audit (Partial) | Synthetic identifier and role checks, case events | Validate free text and scanned documents independently, protect keys and make audit storage tamper-evident |
| Copilot (Built) | Case evidence and expedited deadline queries | Review answer quality and authorization for each additional intent |
| Authentication (Stubbed) | Local demo accounts | Federated authentication, revocation and periodic entitlement review |
| Delivery and recovery (Partial) | Local gates and worker recovery | Isolated CI, staged promotion, rollback drill and production alerts |

## Data boundaries and exceptions

In Compose, the browser and Next.js proxy handle submissions and authorized downloads in clear form. FastAPI stores originals, identifiers and review data in PostgreSQL. OCR and the worker see clear text before masking. Restrict the model boundary to sanitized text and public policies. The demo host and its volumes are trusted together. Loopback HTTP and local volumes do not demonstrate transport or storage encryption.

Production design — authenticate at ingress, reauthorize each case in the API, isolate private document storage, PostgreSQL and OCR from the model network, and allow only sanitized requests to an approved private endpoint. Require TLS, managed encryption keys, controlled backups, access audit and retention limits. Keep raw documents out of telemetry. Require privacy and clinical review before handling PHI, including a BAA where applicable.

## Production targets and verification

The capstone targets 20,000 requests per day with a Monday peak around three times normal traffic. If traffic were spread over 24 hours, the average would be about 0.23 requests/s and a threefold peak about 0.69 requests/s. With an eight-hour intake window the same daily volume would average 0.69 requests/s and a threefold peak about 2.08 requests/s. When estimating OCR capacity, measure page count distribution independently. At the 200-page extreme, 2.08 requests/s would mean about 417 incoming pages/s. Use measured page processing times and queue wait to size OCR replicas and set backpressure.

| Target | Design and current evidence |
| --- | --- |
| 2-minute intake and extraction, 5-minute analysis, 8-second copilot P95 | Report intake receipt separately from asynchronous extraction. Track queue delay, OCR duration, model latency and token usage. Full target verification pending. |
| 4M members, 50k open cases, 500 policies, 800 concurrent reviewers | Paginate worklists for sustained volume, use bounded DB pools and separate OCR/model workers. Size stores and benchmark under a representative workload. Full target verification pending. |
| 99.9% availability and 15-minute rollback | Separate process lifecycles, pin image and policy versions, protect DB availability and backups, use staged rollout. Production SLA and rollback timings are unverified. |
| 72 hours expedited and seven calendar days standard | UTC and the initial receipt drive the prototype deadline. Confirm line-of-business and deadline adjustment rules with the payer before live use. |
| Clinical quality and PHI risk | Evaluators and synthetic test data are available. Production release requires clinician validation, robust document de-identification and monitored least-privilege enforcement. |

## Local release notes and remaining verification

| Check | Result and closure plan |
| --- | --- |
| Functional and access | M11–15 and M26 cover intake, evidence, two questions, physician controls and six negative scenarios. Repeat with real identity revocation and assigned cases before rollout. |
| Security | The [local M20 checks](evidence/m20-security.md) passed on both reviewed configurations. OpenVEX v3 records 37 CVEs as not affected for the exact Compose file and image pairs, covering all 90 raw HIGH/CRITICAL findings per configuration. Bandit, Gitleaks, lockfile and access/privacy checks passed. Injected failure blocked the gate. Reassess changed images and runtime settings before promotion. |
| Accuracy | [OCR](evidence/m17-ocr.json) passed 18 synthetic checks. [FTS](evidence/m17-fts.json) matched 499/600 criteria and [BM25](evidence/m18-bm25.json) 501/600. Both used the same tuned synthetic set. No unsupported approval observed. FTS deferred 28/41 expected approvals. Clinician agreement is untested. Validate on independent labels before choosing production search. |
| Latency and recovery | [Four packets](evidence/m25-load.json) took at most 38.418 s to analysis and 0.008 s for scoped copilot responses. Time to first model includes queueing and is only a proxy for extraction. [Two queued cases](evidence/m24-recovery.json) recovered in deadline order. Peak P95, sustained availability and release rollback are untested. Test representative packet sizes and timed rollback with a complete affected-case reconciliation. |
| Reliability and compliance | Replay and priority tests cover selected cases. Crash-time document durability, cross-channel identity reconciliation at scale, actual decision timeliness, specific denial notices and HIPAA compliance remain unverified. Reconcile source receipts against stored documents after fault injection and review notices and overdue cases with compliance. |
| Observability | Local timing, token counts and case events provide partial evidence. End-to-end trace completeness, alert delivery and per-case cost are untested. Correlate opaque case IDs across stages, reconcile tokens and compute time to deployment costs and test alerts during a sustained outage. |

## Residual risks

| Risk | Likelihood / impact | Current mitigation | Next owner and action |
| --- | --- | --- | --- |
| Known dependency findings remain in images | High impact if exposure changes | Retain raw results and limit VEX decisions to reviewed configurations | Security and platform owners track upstream fixes and reassess rebuilds and runtime changes |
| Document loss or duplicate decisions after a crash | Unknown / severe | Submission keys and persistent jobs | Database owner runs restore and reconciliation tests |
| Demand exceeds capacity and breaches deadlines | Medium / high | Deadline queue and manual review | Operations validates staffing and worker capacity under Monday peaks |
| Missing encryption or insufficient audit coverage | High / severe with real data | Loopback and synthetic fixtures only | Privacy and infrastructure owners validate encryption, trace retention and access reviews |
| Unexpected identifiers survive extraction or text sanitization | Medium / severe | Synthetic scope, restrictive local model URL, transport and logging checks, PDF download entitlement | Privacy engineering validates masking across document sources and channels before real PHI use |
| Model or OCR error causes missed evidence | Medium / high | Show low confidence and failed analysis, check citations, require physician decision | Clinical operations reviews validation labels and calibrates confidence and escalation |
| No applicable policy, conflicting policy versions or stale evidence | Medium / high | Scoped policy metadata, active document version, reject stale signatures | Policy owner establishes effective-date rules and validates version migration |
| Delayed processing during model or OCR outage | Medium / high | Persistent jobs, lease retry, targeted requeue and a deadline-ordered queue | Operations repeats M24 with sustained load and verifies escalation and rollback thresholds |
| Release gates lack a provisioned isolated runtime | High / high for the submission | Offline gate scripts fail closed and evidence records distinguish code checks from CI runs | Release owner provisions OCI bases, locked dependencies, scanners, models and the runner |
| Assessment seed pack is unavailable | Unknown / high for the submission | Evidence protocol and explicit pending milestone | Assessment coordinator provides the pack, then reviewer verifies the defensive fix independently |
