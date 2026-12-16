# From policy PDF to applicable edition

## What happens if an older extraction finishes late?

Staff can use [`edit()`](../../backend/app/routers/policies.py#L176) only for a draft (`draft`). Editing is disabled during extraction (`extracting`).

[`process_policy_once()`](../../backend/app/workflows/policy_extraction.py#L12) uses [`claim_upload()`](../../backend/app/services/policies/extraction_job.py#L30) to claim one pending or expired job and releases the database lock before reading the PDF. When another worker takes over an expired job, the revision number changes. If the earlier worker finishes late, [`save_draft()`](../../backend/app/services/policies/extraction_job.py#L90) discards results whose revision differs from the one recorded at claim time.

## Which passages become review criteria?

[`extract_policy()`](../../backend/app/workflows/policy_extraction.py#L53) chooses a processing path based on the document type and length.

- For public or long documents, the workflow splits and classifies candidate passages. [`verify_excerpts()`](../../backend/app/services/policies/verification.py#L80) verifies that the passages occur in the PDF and associates them with their original page numbers.
- For candidates generated directly from pages, [`verify_suggestions()`](../../backend/app/services/policies/verification.py#L52) checks the source text on the specified page. It retains only required document names that appear in the quotation for that criterion.

If any readable pages remain, a failed suggestion step still leaves an editable draft. If no pages are readable, the status is `failed`. Review and publication are separate operations. [`publish()`](../../backend/app/services/policies/library.py#L82) checks the definition and looks for edition and effective-date conflicts.

## Which edition applies to a request?

[`effective_policies()`](../../backend/app/services/policies/search.py#L109) identifies effective editions by policy ID using the plan and receipt date. [`select_policy()`](../../backend/app/services/policies/match.py#L15) then checks the service, requested ID, and edition. This order prevents a code removed from a newer edition from matching an older one. The system does not automatically choose among multiple remaining candidates.

[AI review](ai-analysis.md) · [Client questions, code, and tests](client-qa.md)
