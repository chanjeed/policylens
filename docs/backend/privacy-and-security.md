# Personal information, display permissions, and audit records

This demo assumes synthetic data. Masking tests cannot guarantee anonymity for all real patient records.

## Before sending data to a model

- For review documents, [`scrub_pages()`](../../backend/app/services/analysis/intake.py#L136) calls [`sanitize_text()`](../../backend/app/privacy/sanitization.py#L172) to mask known identifiers, contact information, names, and similar data. [`_mask_dates()`](../../backend/app/privacy/sanitization.py#L116) converts dates to offsets from a reference date to preserve intervals between visits and handles dates of birth separately.
- For Copilot, [`mask_copilot_text()`](../../backend/app/privacy/sanitization.py#L157) masks full names from the patients table, known identifiers and structured contact formats. A directory lookup failure blocks the call. Unregistered names and standalone first or last names may be sent to the selected provider. Use synthetic data only.

## Who can see what?

With `POLICYLENS_DEMO_ACCOUNTS=1`, `GET /api/demo-usernames` lists enabled usernames and `POST /api/session` accepts a username alone. Anyone with access can assume any active role, including system administrator. Keep both services on loopback with synthetic data only. Explicitly supplied passwords are verified. Disabling demo mode hides the list and rejects demo sessions. The [user directory](er-diagram.md) supplies roles and provider scope on each request.

[`authenticate()`](../../backend/app/services/auth.py#L160) checks session signature, expiration and revocation. After case access checks, [`case_identifiers()`](../../backend/app/routers/case_intake.py#L80) requires `view_case_ids` for Member ID and Provider ID. Nurses and physicians have this permission. [`download_original()`](../../backend/app/routers/documents.py#L133) separately requires `unmask`, granted only to physicians.

## Tracing a final decision

[`audit_decision()`](../../backend/app/services/cases/decision_rules.py#L192) collects the signer, document version, presence of a reason, agreement with the recommendation, and references to the analysis, policy, and citations. [`audit()`](../../backend/app/services/audit.py#L8) writes the record in the caller’s database transaction. Rolling back that transaction also rolls back the audit entry. Separate [technical logs](../../backend/app/observability/telemetry.py) measure processing time and related metrics.

[Client questions, code, and tests](client-qa.md)
