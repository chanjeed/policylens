# From policy PDF to applicable edition

## How does an administrator create a new version?

**Edit as new version** calls `POST /api/policies/{policy_id}/copy` with the published edition's current `revision`. The API locks the source edition and returns a new draft (201) with the same PDF, pages and reviewed content. It clears the effective date, proposes a version and records the source and draft IDs in the audit log. A stale revision or non-published source returns 409. Copying skips extraction and leaves the original edition available to historical cases.

**Upload new version** sends a PDF and the published or retired edition ID. [`new_version_definition()`](../../backend/app/services/policies/library.py#L83) retains the source, plan ID and policy ID and suggests a version. Both upload and copy preserve all three values when editing the draft. Extraction preserves these fields on retries. The administrator can edit the version, save the draft and compare criteria by ID before publication. The upload audit event keeps the original edition ID.

## What happens if an older extraction finishes late?

Staff can use [`edit()`](../../backend/app/routers/policies.py#L190) only for a draft (`draft`). Editing is disabled during extraction (`extracting`).

[`process_policy_once()`](../../backend/app/workflows/policy_extraction.py#L12) uses [`claim_upload()`](../../backend/app/services/policies/extraction_job.py#L29) to claim one pending or expired job and releases the database lock before reading the PDF. When another worker takes over an expired job, the revision number changes. If the earlier worker finishes late, [`save_draft()`](../../backend/app/services/policies/extraction_job.py#L89) discards results whose revision differs from the one recorded at claim time.

## Which passages become review criteria?

[`extract_policy()`](../../backend/app/workflows/policy_extraction.py#L53) chooses a processing path based on the document type and length.

- For public or long documents, the workflow splits and classifies candidate passages. [`verify_excerpts()`](../../backend/app/services/policies/verification.py#L80) verifies that the passages occur in the PDF and associates them with their original page numbers.
- For candidates generated directly from pages, [`verify_suggestions()`](../../backend/app/services/policies/verification.py#L52) checks the source text on the specified page. It retains only required document names that appear in the quotation for that criterion.

If any readable pages remain, a failed suggestion step still leaves an editable draft. If no pages are readable, the status is `failed`. Review and publication are separate operations. [`publish()`](../../backend/app/services/policies/library.py#L105) checks the definition and looks for edition and effective-date conflicts.

## Which edition applies to a request?

[`effective_policies()`](../../backend/app/services/policies/search.py#L109) identifies effective editions by policy ID using the plan and receipt date. [`select_policy()`](../../backend/app/services/policies/match.py#L15) then checks the service, requested ID, and edition. This order prevents a code removed from a newer edition from matching an older one. The system does not automatically choose among multiple remaining candidates.

[AI review](ai-analysis.md) · [Client questions, code, and tests](client-qa.md)
