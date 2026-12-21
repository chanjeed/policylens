# PolicyLens release notes and evaluation evidence

**21 December 2026 · Local prototype. Promotion remains on hold.** The reviewed images passed their scoped security check. The complete release pipeline, 200-case clinical gate and production-scale performance have not been verified for this build. The December 21 review covers documentation and packaging. It did not start the application or repeat a model evaluation.

## What to verify

| Area | How to check | Evidence and limits |
| --- | --- | --- |
| Intake and deduplication | Follow the [fax and JSON example](../../README.md#4-running-the-application). Compare the original deadline and linked documents after merging. | [Browser checks](browser-gates.md#cross-channel-consolidation) confirmed the merge and reanalysis after an earlier failure. FHIR support covers a limited request format. |
| Clinical review | Inspect the cited page, ask Copilot about missing evidence and expedited deadlines, then inspect the decision history. | [Copilot checks](browser-gates.md#case-copilot) recorded 32.009 seconds on the first revised MRI question. Faster repeats do not establish the eight-second P95 target. |
| Privacy and decision authority | Run the [access tests](../../README.md#5-testing--quality-checks) and check rejection events. | [Six negative scenarios and masking tests](assessment-privacy.md) used synthetic identities. Authentication, eligibility and notice delivery are simulated. Fax intake uses files. |
| Container security | Compare both image IDs and the deployment files with the [reviewed configuration](runtime-hardening.md). | [Raw inventory](trivy-hardened.csv) includes 93 HIGH and two CRITICAL rows. Scoped VEX decisions leave zero blocking rows. Reassess other builds. |
| Resilience | Review the [load and recovery procedure](../engineering/release-evidence.md) for isolated testing. | [Measured workload and incident review](assessment-performance.md) and [post-recovery checks](milestones.md) cover small trials. Recovery by reprocessing does not prove rollback within 15 minutes. |
| Release controls | Check each failed gate and the later staging run in the [pipeline record](p0-08-release.md). | Historical runs demonstrate the controls. They do not authorize this build. |

See the [capability matrix](../readiness.md#capability-scope), [production targets](../readiness.md#production-targets-and-verification) and [risk owners](../readiness.md#residual-risks) for open work.

## Reading the local results

The [review screen](../../docs/customer/05-demo/README.md) distinguishes a confirmed AI recommendation from a request for manual review. New cases enter normal processing without predefined findings or signatures. A worker may request manual review without calling a model, as with the attachment-free FHIR example. The walkthrough reuses synthetic evaluation material, so it provides no independent accuracy estimate.

## Local regression review

The isolated PostgreSQL 16 run used MedCPT retrieval and reranking with Ollama Qwen2.5 7B. All 18 jobs finished on the first attempt. Generation was recorded for 17 cases. Case 1049 had no attachments and went directly to manual review. There were nine approval recommendations, nine holds, zero preset analyses and zero signed decisions.

The [criterion results and citations](local-review.csv) contain three rows per case. Count each case once for recommendations. Empty reference fields indicate an unscored item. The 13 labelled cases matched 13/13 recommendations and 39/39 criteria after validation, up from 38/39 criteria. All 37 required excerpts appeared in their respective citations. These checks measure text inclusion. They do not establish clinical accuracy.

| Case | Observation | Outcome |
| --- | --- | --- |
| 1047 | The model initially rejected a request grouped with administrative codes. Separating the request field preserved the exact quote. | All three criteria met. The recommendation changed from hold to approve. A physician must still handle second review. |
| 1058 | The model recognized five completed weeks against a six-week minimum. It still marked the alternative finding present. The citation explicitly denied the entire finding, so validation corrected that path. | Criterion 2 changed from unclear to unmet. The case stayed on hold. |
| 1062 | The record supported the alternative finding even though the treatment duration was insufficient. | The alternative remained met and the recommendation stayed approve. |

Only 1047 and 1058 changed at criterion level. A separate source check covered the five unlabelled cases. Cases 1046 and 1048 lacked reports, 1049 lacked attachments, and 1047 and 1050 had support for all three criteria. These five cases are excluded from the agreement measures.

The focused backend run passed 232 tests in the development workspace. The distributed suite covers 230 of those checks. Two developer-only fixture checks are excluded with their local tooling. This regression sample includes cases used to diagnose the errors. It cannot support an independent accuracy claim or a production release decision.

## Evidence history

The [capability matrix, exceptions and risk register](../readiness.md), [nine ADRs](../adr/README.md), [historical release review](assessment-release.md) and [project README](../../README.md) cover the engineering documentation on page 6. See the [20 December browser and gate checks](browser-gates.md) for the earlier local results.

- **Workflow** — The [earlier browser review](assessment-flow.md) reported a duplicate merge failure and a Copilot timeout. Both operations completed in Chromium with local inference on 20 December. The first MRI response after the change exceeded eight seconds.
- **Release** — [CI records](p0-08-runs.json) show functional, security and clinical blocks in runs 49622616599, 49622931930 and 49623259477. The passing staging run 49623691270 applies to an earlier revision. Full gates, load tests and recovery were not repeated for this change. Production-scale NFRs remain unverified.

## Historical recommendation agreement

Both runs used synthetic Core labels without clinical sign-off, MedCPT embeddings and reranking, and GPT-6 Luna. Each row represents a separate run.

| Evidence | Recommendations | Criteria | Reference quotes | Approval recall |
| --- | ---: | ---: | ---: | ---: |
| [17 Dec 2026 presentation, slide 10](../../docs/customer/01-presentation/PolicyLens_EN.pdf#page=10) | **186/200 (93%)** | 576/600 | 559/560 | **22/36** |
| [16 Dec staging, commit `00c35e8`](p0-08-release.md) | 200/200 | 598/600 | 560/560 | 36/36 |

The presentation covers one trial across 20 policies. The system held 14 reference approvals for review and made zero unsupported approvals. The cause of the difference between runs remains unverified. Neither result establishes the accuracy of the current build.

The December 17 summary was checked against local run `20517ea6-f653-473c-b4da-b51c9557544d`. The raw Core JSON is outside version control. Its SHA-256 is `01739feaffabe9aaeda9db50c7825d0ef607d077a8a4adb44329136b8bb4a769`.

## Engineering evidence

| Review area | Evidence and limits |
| --- | --- |
| Architecture, decisions and scope | [Architecture](../design/architecture.md), [decision records](../adr/README.md) and [capability review](assessment-design.md) distinguish the prototype from planned services. Capacity projections remain untested at scale. |
| Data and extraction | [Dataset review](assessment-data.md), [evaluation method](../../backend/evals/README.md) and [fax results](assessment-fax.md). The 793/858 correct fields cover member ID, service date and specialty only. |
| Workflow and performance | [Browser retest](browser-gates.md), [historical browser walkthrough](assessment-flow.md), [load results](assessment-performance.md) and [Copilot stream checks](copilot-stream.md). The retest used a local model and synthetic documents. |
| Release notes, risks and exceptions | [Gate records](p0-08-runs.json), [privacy checks](assessment-privacy.md) and [release review](assessment-release.md). The staging pass applied to specific images. The separate snapshot based on `ad4d325` had 81 API and 9 frontend blocking scanner rows. Current release readiness and clinical generalization remain unverified. |
| Recovery | The [worker recovery drill](m24-recovery.json) covers two reprocessed cases. The [later performance review](assessment-performance.md) distinguishes queueing a retry from completing recovery. |
