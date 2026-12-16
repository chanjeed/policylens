# Monitor case analysis

In the local environment for synthetic data, open **System Admin → Policy library → Operations**. The dashboard refreshes roughly every 30 seconds while open. It works without Phoenix. No notifications are available while the dashboard is closed.

## AI Quality

As a System Admin, select **AI Quality** under **Operations**. Choose a synthetic evaluation run registered using the [evaluation instructions](../../backend/evals/README.md). Each record is a snapshot taken during evaluation. Refresh the list manually after registering a run. Opening this view does not call the model.

Recommendation agreement measures the share of all cases matching the reference recommendation. Approval recall measures how many cases eligible for approval received an approval recommendation. A false hold occurs when an eligible case goes to review or is held. Unsupported approvals include approval recommendations for reference holds and those that fail policy applicability or citation checks. Read each policy and service code metric alongside its denominator. Check completion counts if processing errors occurred.

The dashboard shows quality gate results separately from regression warnings. A drop in approval recall from 23/36 to 22/36 triggers a warning even if the gate passes. The baseline chosen at import may differ from the immediately preceding run. Missing or incomparable measurements provide no evidence of improvement. Synthetic evaluations cannot establish a physician’s final decision or authorize production release.

## Physician feedback and reassessment

When a physician selects **Feedback category** under **Reviewer decision** and signs, finalization creates an evaluation candidate. For dual signatures, only the second signer’s category counts. A final signature without a category counts as **Unclassified** and creates no candidate. Under **AI Quality**, **Physician feedback** covers final signatures for the current document version. It distinguishes historical signatures whose analysis status is unknown from cases with no analysis at signing. Disagreement between AI and physicians alone cannot establish an error rate.

In the synthetic demo, use SYN-SVC-001 for DEMO-HEALTH. As a physician, open **Evaluation candidate** on a finalized case, choose **Select for evaluation**, and open CASE-FB-001 under **Synthetic example**. A specialist must check the fictional example’s expected recommendation, individual criteria, citations and pages. Only if these are valid should the reviewer check the confirmation box and choose **Accept example**. Choose **Dismiss candidate** to pass. Both actions preserve the signature. Each synthetic example can be accepted for only one candidate.

If no unused example matches, leave the candidate selected. Create a fictional PDF in `dataset/synthetic_policies/evaluation/feedback/`, add an entry in the same format to `feedback_cases.json`, and update the evaluation environment. Never copy case IDs, original text or free text. Give new examples new IDs and leave accepted files intact. Adding an example to the catalog alone does not include it in evaluation.

After acceptance, [rerun and register the evaluation locally](../../backend/evals/README.md#evaluate-reviewed-feedback-separately), then refresh **AI Quality**. Feedback results fall outside the fixed 200-case gate. Check recommendation agreement and false holds even without warnings. Warnings flag regressions against the baseline and may miss a problem that recurs in both runs.

## Interpret the metrics

- Intake counts cases received in the last 24 hours. Completed analyses count document versions and may include repeated analysis of a case. Hourly trends run from oldest to newest.
- Analysis success rate divides completions by completions plus terminal failures. Pending retries are excluded. A completed analysis counts as successful even when it calls for human review. This metric measures processing reliability, not clinical accuracy.
- Mean duration runs from job creation through result storage for completed analyses, including waits and retries. See [Phoenix](phoenix.md) for inference time alone.
- Job counts cover all time, grouped by status, and exclude policy extraction and indexing. Read overdue cases separately from those due in the next 24 hours. Cases requiring review may also appear in either deadline count.

## Investigate and recover from failures

Recent errors show up to five events from the past 24 hours, newest first. These include analysis failures and retries, model call failures, policy extraction errors and indexing retries. If proposal generation fails during policy extraction, a draft may remain when source text was readable.

**Stalled** indicates an expired worker lease or a runnable case waiting at least 10 minutes without an active lease. This provisional prototype threshold is independent of business review deadlines.

1. Check the last refresh time. If the dashboard cannot retrieve data, check API and database connectivity. The dashboard alone cannot distinguish between failures in these two services.
2. The dashboard infers worker status from case job leases and their expiration times. An idle state cannot confirm worker health. If work stalls, run `docker compose ps worker` in the same environment used at startup. A response from Ollama does not guarantee successful model loading or inference.
3. Check the error time and type. If tracing is enabled, select **Open Phoenix** and find `case.analysis` at the same time. Never send case identifiers. For a custom port, set the matching `POLICYLENS_PHOENIX_PORT` when starting the frontend.
4. After resolving the cause, open case details with a role authorized to handle the synthetic case, such as Nurse. Retry only if analysis failed for the current version, the case requires review and **Retry AI analysis** appears. The deadline stays unchanged. Refresh to check the job status and analysis result. Historical failures remain visible after recovery.
