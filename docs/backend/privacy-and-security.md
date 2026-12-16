# Personal information, display permissions, and audit records

This demo assumes synthetic data. Masking tests cannot guarantee anonymity for all real patient records.

## Before sending data to a model

- For review documents, [`scrub_pages()`](../../backend/app/services/analysis/intake.py#L136) calls [`sanitize_text()`](../../backend/app/privacy/sanitization.py#L164) to mask known identifiers, contact information, names, and similar data. [`_mask_dates()`](../../backend/app/privacy/sanitization.py#L104) converts dates to offsets from a reference date to preserve intervals between visits and handles dates of birth separately.
- For Copilot, [`mask_copilot_text()`](../../backend/app/privacy/sanitization.py#L145) applies roster-based masking and shared protections, then runs local named entity recognition on nonempty text to identify names and similar entities. If protection fails, the system cancels the affected model call.

## Who can see what?

[`authenticate()`](../../backend/app/services/auth.py#L111) checks the session signature, expiration, and revocation status. After checks for account permissions and case access, [`case_identifiers()`](../../backend/app/routers/case_intake.py#L50) and [`download_original()`](../../backend/app/routers/documents.py#L133) require unmasking privileges. A nurse’s document review permission alone does not grant access to originals.

## Tracing a final decision

[`audit_decision()`](../../backend/app/services/cases/decision_rules.py#L192) collects the signer, document version, presence of a reason, agreement with the recommendation, and references to the analysis, policy, and citations. [`audit()`](../../backend/app/services/audit.py#L8) writes the record in the caller’s database transaction. Rolling back that transaction also rolls back the audit entry. Separate [technical logs](../../backend/app/observability/telemetry.py) measure processing time and related metrics.

[Client questions, code, and tests](client-qa.md)
