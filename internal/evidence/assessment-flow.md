# Live workflow | 16 December 2026

**Partial.** Isolated Compose stack with PostgreSQL, real API, worker, Chromium, 20 ready synthetic policies, local MedCPT reranking and OpenAI configured for eligible synthetic calls. The profile retains local Ollama processing for privacy and routing. Configuration alone cannot establish which model handled a specific request. Only synthetic submissions were used. The dedicated containers, volumes and networks were removed after the test.

## Reproduction and observations

1. Use the [demo preparation](../../scripts/prepare_demo.py) instructions with the synthetic fixtures described below. Send the synthetic MRI E attachment for SYN-SVC-001 through the provider JSON endpoint. The expedited deadline was 72 hours from receipt. The worker returned two met criteria and one unclear, two citations and pend_for_review. No final decision existed.
2. Open Policy & evidence, Documents and History as physician. Chromium showed two quotations, an analysis entry and a masked PDF different from the attachment. The authorized original matched the submitted bytes. Byte differences alone cannot establish complete redaction.
3. As intake, submit the generated image fax and replay the exact payload. The case ID and initial receipt matched. Submit the paired portal JSON under a different external ID for the same provider. The fax job failed with analysis_unavailable after four attempts. Both records ended in needs_review with zero merge candidates and three missing fields on the fax. No manual field edits were made. Cross-channel consolidation failed in this run.
4. Seed three expedited intake reviews directly in the isolated database with deadlines about 2, 12 and 36 hours away. These are controlled queue fixtures. In Chromium, the MRI question showed an error after 180.734 seconds and the stored intent was unavailable. A second attempt yielded no verifiable answer within the observation window. The 24-hour question took 291.669 seconds and returned both in-window IDs in order, excluded the control and matched a review-blocker keyword. The UI indicated OpenAI. Per-case explanation quality was not independently scored. Local inference logged HTTP 500 responses during the exercise. Causation was not isolated.
5. Choose Deny, supply an independent synthetic reason, then select Confirm denial. The first harness used the wrong confirmation label and timed out. After correcting the selector the API returned 200. A single physician denial was audited. Recommendation, deadline and document version stayed unchanged.
6. A separate scripted navigation from queue to MRI evidence to history took 857 ms cumulatively (225 ms to queue and 832 ms to evidence). This excludes narration, inference and sign-off. The first two questions alone consumed 472.403 seconds with one failure. The full ten-minute rehearsal remains unverified.

## Complementary tests

With network disabled, run from backend using the snapshot dependencies. All 56 passed in 8.59 seconds. Some overlap the [privacy suite](assessment-privacy.md). The tests do not establish live success for approval, dual sign-off or every override.

```sh
python -B -m pytest -p no:cacheprovider --tb=no -q tests/api/test_second_review.py tests/api/test_nurse_approval.py tests/services/cases/test_decision_audit.py tests/services/cases/test_content_duplicates.py tests/agents/test_copilot_workflow.py tests/api/test_workspace_copilot.py
```
