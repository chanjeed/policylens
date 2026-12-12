# PolicyLens readiness and residual risk

This release candidate is evaluated using public and synthetic fixtures. The [milestone record](milestones.md) describes the checks with evidence. The [release evidence instructions](release-evidence.md) describe the checks to run on a provisioned environment.

## Capability scope

| Capability | Prototype implementation | Production additions |
| --- | --- | --- |
| Intake and deduplication | FAX upload, portal JSON, original storage, submission identity and UTC deadlines | Authenticate channel gateways, map FHIR PA requests to the intake contract, validate payer profiles and perform delivery reconciliation |
| Review queue and decisions | Role-scoped workbench, immutable document versions, controlled physician decisions and second review | Entra ID and assignment entitlements, approval policy owner, licensed reviewer validation, correspondence and review operations |
| Model processing | Tesseract and local Ollama, scoped analysis, constrained recommendations and checked citations | Validated model and embedding versions, production PHI controls, secure hosting review and clinical validation |
| Search | PostgreSQL FTS plus pgvector and a comparable BM25 path | Compare using the same evaluation corpus and concurrent traffic, publish versioned indexes, add migration and rollback procedures |
| Integrations | FAX server, provider credential verification, eligibility and letter delivery are simulated | Connect to authoritative systems and exercise failure handling, delivery confirmation and contract tests |
| Provider access | Scoped case status API | Delegated provider access, notifications and a dedicated portal |
| Advanced workflows | Designed only | Reviewer-approved letter drafts and appeals, eligible provider analytics and gold-carding, override feedback, fairness evaluation across cohorts and dashboards |
| Multi-agent experiments | Designed only | Compare additional orchestration against the single workflow using acceptance, latency, safety and cost data |

## Production targets and verification

The capstone targets 20,000 requests per day with a Monday peak around three times normal traffic. If traffic were spread over 24 hours, the average would be about 0.23 requests/s and a threefold peak about 0.69 requests/s. With an eight-hour intake window the same daily volume would average 0.69 requests/s and a threefold peak about 2.08 requests/s. When estimating OCR capacity, measure page count distribution independently. At the 200-page extreme, 2.08 requests/s would mean about 417 incoming pages/s. Use measured page processing times and queue wait to size OCR replicas and set backpressure.

| Target | Design and current evidence |
| --- | --- |
| 2-minute intake and extraction, 5-minute analysis, 8-second copilot P95 | Report intake receipt separately from asynchronous extraction. Track queue delay, OCR duration, model latency and token usage. Full target verification pending. |
| 4M members, 50k open cases, 500 policies, 800 concurrent reviewers | Paginate worklists for sustained volume, use bounded DB pools and separate OCR/model workers. Size stores and benchmark under a representative workload. Full target verification pending. |
| 99.9% availability and 15-minute rollback | Separate process lifecycles, pin image and policy versions, protect DB availability and backups, use staged rollout. Production SLA and rollback timings are unverified. |
| 72 hours expedited and seven calendar days standard | UTC and the initial receipt drive the prototype deadline. Confirm line-of-business and deadline adjustment rules with the payer before live use. |
| Clinical quality and PHI risk | Evaluators and synthetic test data are available. Production release requires clinician validation, robust document de-identification and monitored least-privilege enforcement. |

## Residual risks

| Risk | Likelihood / impact | Current mitigation | Next owner and action |
| --- | --- | --- | --- |
| Unexpected identifiers survive extraction or text sanitization | Medium / severe | Synthetic scope, restrictive local model URL, transport and logging checks, PDF download entitlement | Privacy engineering validates masking across document sources and channels before real PHI use |
| Model or OCR error causes missed evidence | Medium / high | Show low confidence and failed analysis, check citations, require physician decision | Clinical operations reviews validation labels and calibrates confidence and escalation |
| No applicable policy, conflicting policy versions or stale evidence | Medium / high | Scoped policy metadata, active document version, reject stale signatures | Policy owner establishes effective-date rules and validates version migration |
| Delayed processing during model or OCR outage | Medium / high | Persistent jobs, lease retry, targeted requeue and a deadline-ordered queue | Operations completes the drill, measures recovery, then verifies alert and escalation thresholds |
| Release gates lack a provisioned isolated runtime | High / high for the submission | Offline gate scripts fail closed and evidence records distinguish code checks from CI runs | Release owner provisions OCI bases, locked dependencies, scanners, models and the runner |
| Assessment seed pack is unavailable | Unknown / high for the submission | Evidence protocol and explicit pending milestone | Assessment coordinator provides the pack, then reviewer verifies the defensive fix independently |
