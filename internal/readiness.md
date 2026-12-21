# PolicyLens readiness and residual risk

This release candidate is evaluated using public and synthetic fixtures. The [milestone record](evidence/milestones.md) describes the checks with evidence. The [release evidence instructions](engineering/release-evidence.md) describe the checks to run on a provisioned environment.

## Current security decision

Start with the [release notes and feature checks](evidence/submission.md).

The [runtime review](evidence/runtime-hardening.md) records 95 raw findings and zero blocking findings after VEX on the exact local arm64 pair. Promotion remains on hold pending full release verification. Earlier assessments below apply only to their own image IDs.

## Issue #3 dependency review (2026-12-15)

The following investigation is historical. Its package counts and image IDs refer to earlier builds.

**Decision for this earlier build — blocked.** The [candidate inventory](evidence/issue-3-fac60ac.json) pins the default Compose input, dependency manifests, Dockerfiles and both Linux arm64 image IDs to `fac60ac934d24dfad773526a711d86db5c625265`. Both builds used a Git archive of that revision, the tag `issue3-fac60ac` and a verified revision label. The Compose hash covers the tracked file as required by the M20 check. It excludes runtime overrides.

With networking disabled, `dpkg-query` confirmed the same package and version for all 81 archived API rows (30 packages) and 9 frontend rows (9 packages). No version change establishes a fix for any row. The API passed `pip check`, which tests dependency consistency. Current advisory counts for the images and lockfile remain unknown. The M20 profiles do not match this configuration.

The [M26 register](evidence/issue-3-m26.csv) covers the 90 package matches from the [archived image IDs](evidence/m27-scope.json). All were Debian packages. The reports listed no fixed version for these rows at scan time. This does not establish current patch availability or runtime impact. The old lockfile result applies only to that check. The backend dependency manifest has since added the Agents SDK, OpenTelemetry and requests. Both Docker builds depend on mutable base tags. No prior VEX decision has been extended.

### Candidate impact review

The [row-by-row review](evidence/issue-3-m26.csv) joins the historical package rows to the pinned candidate by service, package and installed version. The first seven fields describe M26. The remaining fields record the candidate review. Each CVE belongs to one evidence group. No row has been dismissed or confirmed fixed.

| Candidate evidence | CVEs | Package rows | Interpretation |
| --- | ---: | ---: | --- |
| file_absent | 5 | 10 | Named component files were absent from the inspected paths. Confirm vendor packaging and scope before excluding them. |
| configuration | 18 | 57 | Default settings support part of the previous rationale. Deployment overrides and remaining assumptions need review. |
| pending | 14 | 23 | Current evidence is insufficient to carry forward the earlier rationale. Prioritize these reviews. |
| Total | 37 | 90 | All remain open. Current advisory totals are unknown. |

Both pinned images ran read-only with networking disabled as their default users (API UID 999, frontend UID 1000). The filename check included symlinks under /usr, /opt and the service directory (/workspace or /app). The final inventory covered 18,609 API entries and 5,381 frontend entries without errors. A wider pass had a read error per image and was excluded. Filename checks cannot rule out bundled or renamed code. The configuration review used [Compose](../compose.yaml), [OCR settings](../backend/app/libs/ocr.py), and ownership and mode checks on the API image. [M20 statements](../ops/m20.openvex.json) supplied historical review questions only.

Platform owns image provenance and rebuild evidence. Security reviews package status, backports and residual impact with Platform. These are the existing risk register roles. Individual assignments remain unconfirmed. Keep each historical row unresolved until the candidate image IDs, resolved configuration, package inventory and corresponding advisory reports establish whether it still applies. Record evidence for each disposition and obtain human approval for any accepted risk.

## Capability scope

**Release decision — blocked.** Use synthetic data on loopback only. The [20 December local checks](evidence/browser-gates.md) cover browser behavior and individual gate checks. The [prior staging pass](evidence/p0-08-release.md) applies only to the reviewed revision and images. See the [setup and demo](../README.md), [checks by milestone](evidence/milestones.md) and [release procedure](engineering/release-evidence.md).

| Capability | Prototype implementation | Production additions |
| --- | --- | --- |
| Intake and deduplication (Built) | FAX, portal JSON and a limited FHIR R4 intake, content matching and human review of uncertain duplicates | Authenticate channel gateways, validate payer profiles and reconcile deliveries |
| Review queue and decisions (Built) | Role-scoped workbench, immutable document versions, controlled physician decisions and second review | Entra ID and assignment entitlements, approval policy owner, licensed reviewer validation, correspondence and review operations |
| Model processing (Built) | Tesseract and local Ollama, scoped analysis, constrained recommendations and checked citations | Validated model and embedding versions, production PHI controls, secure hosting review and clinical validation |
| Search (Built) | BM25, pgvector and reviewed policy editions with saved indexes | Verify migration, peak load, rollback and relevance on independent cases |
| Integrations (Stubbed) | FAX server, provider credential verification, eligibility and letter delivery are simulated | Connect to authoritative systems and exercise failure handling, delivery confirmation and contract tests |
| Provider access (Partial) | Synthetic provider form, submission status and document responses | Delegated access, credentials, notifications and delivery integration |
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

The [current review](evidence/submission.md) summarizes the local checks and open release gates. The milestones below document earlier test conditions.

| Check | Result and closure plan |
| --- | --- |
| Functional and access | M11–15 and M26 cover intake, evidence, two questions, physician controls and six negative scenarios. Repeat with real identity revocation and assigned cases before rollout. |
| Release gates | The [clinical checks](evidence/m21-clinical.json) and [three local gate checks](evidence/m22-local.json) used m20b2 (application source `6638537`). The historical M26 build used `087e985`. Re-run all gates for any release candidate and obtain CI run links before staging. |
| Earlier image reviews | [M20](evidence/m20-security.md) applies only to two reviewed configurations. The [M26 images](evidence/m27-scope.json) had 81 API and 9 UI findings, all unmatched by OpenVEX v3. The 37 CVEs and affected package identifiers match the earlier inventory. Review changed input paths, packages and runtime settings before considering new decisions. The lockfile had zero findings. The separate access and privacy run passed 20 tests after restoring the isolated Compose network. |
| Accuracy | [OCR](evidence/m17-ocr.json) passed 18 synthetic checks. [FTS](evidence/m17-fts.json) matched 499/600 criteria and [BM25](evidence/m18-bm25.json) 501/600. Both used the same tuned synthetic set. No unsupported approval observed. FTS deferred 28/41 expected approvals. Clinician agreement is untested. Validate on independent labels before choosing production search. |
| Latency and recovery | [Single-worker measurements](evidence/m25-timed.json) on m20b2 used two-page synthetic PDFs. With two concurrent submissions, P95 was 50.852 s to extraction, 95.272 s to analysis and 0.010 s per saved-result query. [Two failed OCR jobs](evidence/m24-ocr-recovery.json) finished in deadline order within 120.645 s after requeue began. Production throughput, availability and deployment rollback remain untested. |
| Reliability and compliance | Replay and priority tests cover selected cases. Crash-time document durability, cross-channel identity reconciliation at scale, actual decision timeliness, specific denial notices and HIPAA compliance remain unverified. Reconcile source receipts against stored documents after fault injection and review notices and overdue cases with compliance. |
| Observability | Local timing, token counts and case events provide partial evidence. End-to-end trace completeness, alert delivery and per-case cost are untested. Correlate opaque case IDs across stages, reconcile tokens and compute time to deployment costs and test alerts during a sustained outage. |

## Residual risks

| Risk | Likelihood / impact | Current mitigation | Next owner and action |
| --- | --- | --- | --- |
| Known dependency findings remain in images | Unknown / high | Retain raw findings and limit VEX decisions to reviewed images and deployment settings | Security and platform owners track upstream fixes and reassess rebuilds and runtime changes |
| Document loss or duplicate decisions after a crash | Unknown / severe | Submission keys and persistent jobs | Database owner runs restore and reconciliation tests |
| Demand exceeds capacity and breaches deadlines | Medium / high | Deadline queue and manual review | Operations validates staffing and worker capacity under Monday peaks |
| Missing encryption or insufficient audit coverage | High / severe with real data | Loopback and synthetic fixtures only | Privacy and infrastructure owners validate encryption, trace retention and access reviews |
| Unexpected identifiers survive extraction or text sanitization | Medium / severe | Synthetic scope, restrictive local model URL, transport and logging checks, PDF download entitlement | Privacy engineering validates masking across document sources and channels before real PHI use |
| Model or OCR error causes missed evidence | Medium / high | Show low confidence and failed analysis, check citations, require physician decision | Clinical operations reviews validation labels and calibrates confidence and escalation |
| No applicable policy, conflicting policy versions or stale evidence | Medium / high | Scoped policy metadata, active document version, reject stale signatures | Policy owner establishes effective-date rules and validates version migration |
| Delayed processing during model or OCR outage | Medium / high | Persistent jobs, lease retry, targeted requeue and a deadline-ordered queue | Operations repeats M24 with sustained load and verifies escalation and rollback thresholds |
| Release gates lack a provisioned isolated runtime | High / high for the submission | Offline gate scripts fail closed and evidence records distinguish code checks from CI runs | Release owner provisions OCI bases, locked dependencies, scanners, models and the runner |
