# Browser and release checks | 20 December 2026

**Local checks on 20 December.** See the [release notes](submission.md) for the latest status. Chromium exercised the Next.js source under test on loopback. The API and worker used the Python source under test mounted read-only, a new PostgreSQL 16 database in memory, MedCPT and local Qwen2.5 7B. No production records or hosted credentials were used. The [16 December report](assessment-flow.md) used a different inference configuration.

## Cross-channel consolidation

The intake account submitted an image-only synthetic fax twice through the API. Both receipts had the same ID and timestamp. The corresponding portal document used the same provider and a different external ID. After OCR and analysis the newer case had one older candidate. No identity fields were manually corrected.

In Chromium the intake user confirmed **Merge cases**. The POST returned 200. The older case kept its original receipt and deadline. The newer URL redirected to the older case. Both submission channels remained linked, the document version advanced to 2 and the new analysis finished on its first attempt. The merged request still needed the conservative care summary. No matching rule was relaxed. The earlier failed job did not recur, and its original cause is unconfirmed.

## Case Copilot

The physician asked the two assignment questions in sequence. The MRI question describes three weeks of symptoms. The synthetic case documents six weeks of treatment, a different fact. The response must reflect the recorded evidence. It identified the missing conservative care summary, showed two citations and retained manual review. For the deadline question, controlled requests due in about 2, 12 and 36 hours tested the 24-hour window. The answer listed the first two in deadline order with intake blockers and omitted the third.

| Browser observation | MRI | Expedited queue |
| --- | ---: | ---: |
| Before the tool selection change | 67.252 s | 3.833 s |
| Revised tool instructions, first pair after restart | 32.009 s | 4.333 s |
| Revised tool instructions, repeat pair | 3.836 s | 5.844 s |
| After the additional context-order change, warm pair | 4.336 s | 3.332 s |

Timing ran from clicking **Ask copilot** until the control was available again. Initially the MRI turn also called case summary and patient history. The revised [local model instructions](../../backend/app/libs/ai/model_client.py) distinguish clinical context from a request for history and specify empty tool arguments. Both final pairs used only `review_criteria` and then only `expedited_risk`, as recorded in the audit events. A separate clinical search originally supplied a forbidden query argument. The updated model call passed the unchanged validator and returned the correct page.

The [live browser test](../../frontend/tests/live-review.mjs) also submitted a fresh MRI request and asked for the case summary after the two questions. The summary previously repeated the queue lookup. Putting the previous topic before the current question removed that extra call in this test. The final audit recorded only `review_criteria`, `expedited_risk` and `case_info` in successive turns. Their server-side durations were 31.368, 3.948 and 2.068 seconds respectively. The test checked the evidence page, masked copy, authorized original, history and explicit confirmation dialog. One physician denial was audited. The recommendation, deadline and document version stayed unchanged.

The table reports browser timings. Server-side measurements are separate. Timing varies with model state and concurrent work. These observations do not isolate the effect of the prompt on latency. The first MRI response exceeded eight seconds. Chat P95 compliance remains unverified.

## Local gate evidence

The [gate script](../../ops/check_release.sh) defines the required checks. All three injected failures returned exit code 1 at the control step. That verifies blocking behavior at this step only. Test groups overlap.

| Gate | Observations | Remaining limits |
| --- | --- | --- |
| Functional | 20 policy editions and 200 evaluation cases verified. 46 backend tests passed. UI, proxy, intake, replay and deadline smoke checks passed over container loopback after host access to the internal network timed out. | The smoke check used an existing UI image. The Chromium walkthrough used current frontend source. |
| Security | 36 access and privacy tests and 10 VEX tests passed. The frontend lockfile scan passed. | These images failed. See the [later image review](runtime-hardening.md). |
| Clinical | 73 decision-safety tests passed. OCR matched 18/18 fields across three packets, with measured packet P95 of 15.614 seconds. | The paid 200-case OpenAI evaluation was not run. Historical Core scores belong to other builds. |

The combined regression run on the final source passed 215 tests with one live test skipped in a network-disabled container. The skipped local search passed separately with Ollama. Tesseract was missing on the host, so the container supplied OCR. These counts include checks already represented in the table.

Bandit reported no medium-or-higher findings at medium-or-higher confidence in the application. The [security recheck](security-recheck.md) documents the five identical manifest rows that triggered Gitleaks, the scoped exception and checks for unintended suppression.

The initial scan used the 13 December database on the existing `review-reuse-1220-r3` images. The API had 80 high and 1 critical rows. The frontend had 8 high and 1 critical. For the current release decision, see the [runtime review](runtime-hardening.md). No hosted workflow, promotion, rollback or production deployment ran.

See the [historical CI records](p0-08-runs.json) and [release procedure](../engineering/release-evidence.md) for the separate staging decision and required checks.
