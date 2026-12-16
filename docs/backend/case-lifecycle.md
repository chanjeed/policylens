# From submission to final decision

## What happens when the same request arrives again?

Portal and FHIR requests go through [`intake_json()`](../../backend/app/workflows/case_intake.py#L21) and faxes through [`intake_fax()`](../../backend/app/workflows/case_intake.py#L32). Both paths converge at [`_record_intake()`](../../backend/app/workflows/case_intake.py#L57). It first looks for a receipt by submitter, channel, and submission key. An identical retry returns the original case. Reusing a key for different content normally produces `submission_key_reused`. Legacy faxes also retain their existing matching logic.

[`candidates()`](../../backend/app/services/cases/content_match.py#L49) checks whether another submission belongs to the same case. It narrows candidates by member, service, and date of service, then checks for conflicts in provider information, diagnosis codes, PDFs, quantities, and costs. [`automatic_match()`](../../backend/app/services/cases/content_match.py#L101) accepts a match only if a single candidate meets the automatic linking requirements. For faxes, [`reconcile_fax()`](../../backend/app/services/cases/duplicates.py#L54) performs matching after OCR.

## What changes the documents or deadline?

[`apply_submission()`](../../backend/app/services/cases/intake_records.py#L85) increments the document version of an existing open case when it receives new documents or field changes. Duplicate documents alone leave the version unchanged. [`_record_intake()`](../../backend/app/workflows/case_intake.py#L57) queues a job if analysis is needed and then saves the receipt.

[`_deadline()`](../../backend/app/services/cases/intake_records.py#L62) sets the deadline from initial receipt at 168 hours for standard cases and 72 hours for expedited cases. [`_shorten_deadline()`](../../backend/app/workers/case_analysis.py#L45) shortens the deadline when extracted urgency indicates expedited handling with confidence of at least 0.85. The general field extraction threshold is 0.82.

Standard intake is the starting point for fax deadline calculations. The staff view shows Pending during analysis, Not detected for unreadable urgency, and Possible expedited for an expedited indication below 0.85. Intake staff check the urgency field, select Standard or Expedited, and save. The deadline stays unchanged until confirmation. Confirmed expedited deadlines still run from initial receipt.

## Who finalizes the decision?

[`decide()`](../../backend/app/workflows/case_decision.py#L14) verifies the role and checks for outstanding information requests, signatures by the intake editor, stale versions, and finalized cases. Only an approval matching an AI approval recommendation can omit the reason. Nurses may sign only approvals that meet ADR 9 and have no restriction from [`nurse_approval_blocker()`](../../backend/app/services/cases/decision_rules.py#L123).

[`_requires_second_review()`](../../backend/app/services/cases/decision_rules.py#L94) compares the higher of the request estimate and configured service cost with the threshold. The default is 10,000, inclusive. The first signature sets `awaiting_second_review`. [`check_signatures()`](../../backend/app/services/cases/decision_rules.py#L55) requires another physician to sign the same decision.

With `POLICYLENS_DEMO_ACCOUNTS=1`, 20 codes have illustrative per-request costs. To test second review without supplying an estimate, use Request form to request knee replacement (`SYN-SVC-003`, 25,000) or spinal fusion (`SYN-SVC-012`, 40,000). After Physician signs, open the same case as Second physician. Lumbar MRI (`SYN-SVC-001`, 1,500) requires only one signature at the default threshold. Setting `POLICYLENS_SERVICE_COSTS` replaces the entire demo cost table.

[Client questions, code, and tests](client-qa.md)
