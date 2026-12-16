# Proposed production architecture and operations

**Unapproved and unverified.** The [release decision](../readiness.md) remains blocked. Current use is limited to local synthetic cases. The following options would test the [design targets](architecture.md). No cloud contract, real data use or clinical operation has been authorized.

## P0 · Keeping intake available

The diagram illustrates one possible Azure deployment. Acknowledge receipt only after confirming durable storage of the source document, case and processing request. If a write to a separate store fails partway through, reconcile records by intake ID to prevent duplicate registration on resubmission. Verify this in failure tests.

```mermaid
flowchart LR
  U[Reviewer] --> W[WAF] --> F[Next.js] --> A[FastAPI]
  I[FAX and FHIR integrations] --> G[Authenticated intake] --> A
  A --> E[Entra ID and case authorization checks]
  A --> D[(PostgreSQL cases, audits and job requests)]
  A --> B[(Private source document storage)]
  D --> Q[Job dispatch] --> O[OCR]
  B --> O
  O --> M[Masking checks] --> L[Approved model environment]
  L --> V[Citation and output validation] --> D
```

Scale the API and workers independently. One option is to manage keys in Key Vault and send stage durations and counts to Azure Monitor. Exclude source text, patient identifiers and prompts from telemetry. Withhold inputs that fail validation from the model and return them for human review.

### Capacity estimates

At the [assignment volume](../readiness.md) of 20,000 cases per day, arrivals average 0.23 cases/second over 24 hours. Assuming an eight-hour intake window, the average is 0.69 cases/second and a threefold peak is 2.08 cases/second. If every case needs OCR, this peak means about 42 pages/second at 20 pages per case on average or about 417 pages/second if every case has 200 pages. Actual Monday morning arrivals, the share requiring OCR and the page count distribution remain unknown.

- For OCR concurrency, round up peak eligible pages/second × measured seconds/page ÷ target utilization. For AI, compare requests and tokens per minute, including retries, with contractual limits.
- Seconds to clear the backlog = queued cases ÷ (cases processed/second − new arrivals/second). A zero or negative difference means the backlog cannot clear. Consider more capacity and manual triage if predicted completion exceeds a deadline.
- Estimate annual storage from daily source volume × operating days, then add version history, audit records and replicas. Measure normal traffic, intake bursts, 800 concurrent reviewers and restart after an outage separately. Record database connections and the age of the oldest waiting job.

### Service objectives and proposed measurements

The figures are existing design targets. The measurement windows are proposals. Confirm contractual service level agreements (SLAs) and statutory or operational deadlines for individual cases separately with the customer.

| Indicator | Target | Proposed measurement |
|---|---|---|
| Availability | 99.9% | Probe intake and review separately each minute. Divide successful minutes by total minutes each month. Report missing observations separately and defer the verdict if data is missing |
| Intake and extraction | P95 within 2 minutes | Receipt to storage of extracted data. Measure intake acknowledgment separately |
| Criteria analysis | P95 within 5 minutes | Analysis request to saved result, including queue time |
| Copilot | P95 within 8 seconds | Submission to complete answer display |
| Rollback | Within 15 minutes | Rollback decision to restoration of the previous version and successful health checks on every target |

Report daily and monthly P95 by stage with sample size, failures, unfinished jobs and missed deadlines. The downtime budget over 30 days is 43 minutes and 12 seconds. If exhausted, the proposal is to pause feature rollout and prioritize recovery.

### Proposed continuity procedures

| Signal | Immediate response and continuity | Conditions for resuming |
|---|---|---|
| Model outage or analysis backlog | Limit automatic retries and maintain intake and manual review | Reprocess in deadline order and reconcile counts |
| OCR outage | Confirm preservation of originals and inspect urgent cases manually | Reconcile the list of pending extractions against completed work |
| Search outage | Hold recommendations and have staff check the applicable policy version directly | Verify versions and citations on known cases |
| Database outage | Stop acknowledging receipt. Direct users to an approved alternate channel or state explicitly that intake failed if none exists | After restoration, reconcile resubmissions and missing cases with intake sources |
| Incorrect recommendation or suspected disclosure | Stop affected processing and rollout and contact clinical and privacy leads | Reassess affected cases and obtain authorization to restart |
| Cost spike or intake surge | Limit nonessential chat and prioritize urgent cases | Recheck unit cost, throughput and predicted missed deadlines |

The incident commander determines impact and scope of suspension. Technical staff restore service. The communications lead issues the first update before the cause is confirmed. A first update could read as follows.

> Since [time and time zone], [affected workflow] has experienced delays. Please use [verified alternative]. We are [action in progress]. Our next update will be at [time and time zone].

After recovery, record the timeline from detection to restart, affected case counts, improvement owners and due dates.

## P1 · Recovery, data protection and technology choices

### Disaster recovery assumptions

The recovery time objective (RTO) is the maximum acceptable interval from failure to restoration. The recovery point objective (RPO) is the acceptable data loss window. Validate these separately from release rollback.

| Scope | Proposed RTO | Proposed RPO and verification |
|---|---|---|
| Cases and signatures | 30 minutes | 5 minutes. Reconcile against intake sources and signature history after point-in-time recovery |
| Originals and audits | 1 hour | Zero loss of acknowledged records. Verify replication to a separate failure domain before acknowledgment and check consistency |
| AI results and indexes | 4 hours | Allow loss of derived artifacts and rebuild from originals and policy versions. Retain the evidence for earlier decisions in audit records |

Consider daily backups, continuous log preservation and quarterly isolated restoration drills. Simulate a regional outage and check key recovery, missing and duplicate records, permissions and citations. Wait for originals and audits to recover before resuming workflows that require them. The proposed 30-minute case recovery target alone cannot guarantee full review availability.

### Checks before using production data

Privacy and Legal should review storage region, authorized readers, encryption, retention periods and deletion evidence for intake, originals, extracted text, model transfers, logs and backups. Test for reappearance of deleted data after restoration, effective access revocation and protection against audit tampering. For external processing, review destinations, reuse terms, HIPAA applicability and required business associate agreements (BAAs). Record approval by clinical and privacy leads. Compliance remains undetermined.

### Decision records under consideration (all proposed)

| Options | Benefits and trade-offs | When to revisit |
|---|---|---|
| Container Apps / AKS | Less management effort versus finer placement control | GPU and network requirements or maintenance effort change |
| PostgreSQL jobs / Service Bus | Atomic updates with cases versus workload isolation. External dispatch requires duplicate handling | Database contention or wait times exceed targets |
| Originals in the database / Blob Storage | Unified restoration versus large-volume storage | Retention costs, restore times or reconciliation results change |
| Tesseract / Document Intelligence | Local processing versus metered costs and external transmission | Accuracy by form type or cost including corrections changes |
| PostgreSQL search / BM25 comparison configuration | Compare operational consolidation and lexical matching | Assess retrieval recall and P95 on the same policy versions |
| Self-hosted / managed AI | Staffing and fixed costs versus transmission constraints and usage fees | Volume, contracts or quality change |
| Single workflow / multiple agents | Easier tracing versus potential gains from follow-up queries | Compare added cost and reduction in unnecessary holds |

Compare a small model for classification and routine extraction plus a more capable model for clinical matching against a single-model approach. Use the same independent cases, policy versions and retrieval conditions. Record incorrect approvals, unnecessary holds, citations, P95, [cost and human review time](business.md#measuring-review-outcomes-and-costs). Submit only candidates that meet safety criteria for clinical and financial review.
