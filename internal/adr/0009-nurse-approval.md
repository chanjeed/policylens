# ADR 9. Conditional approval by nurses

2026-12-15. Adopted for the prototype.

## Decision

[Page 3 of the assignment](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3) requires a physician for denials and partial approvals, and [page 5](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=5) includes nurses among final decision makers. The assignment leaves the scope of nurse approval unspecified. This implementation allows a nurse to review the evidence and approve the full request only when all of the following hold.

- AI recommends `approve` for the latest document version. At least one criterion exists and every criterion is `met` with a valid citation.
- `review_flags` and `missing_fields` are empty. No request for additional information awaits a response and no further corroboration is needed.
- The higher of the estimate and the configured service cost is positive and below the high-cost threshold. Cases with unknown costs or pending second review are ineligible.
- The case has not merged into another case, is `ready`, and has no previous signature. The signing nurse did not edit the case at intake.

Because a case can change after the page loads, the API rechecks these conditions at signature time and audits approvals and rejected actions. Only physicians may deny, partially approve, override a recommendation, or sign a high-cost case. Nurses gain no new permissions to correct evidence manually or view original documents.

## Alternatives and impact

Requiring physician signatures for every case leaves straightforward cases waiting for a physician. Conditional nurse approval maintains human review and lets physicians focus on exceptions. However, if an extraction error or missing documentation puts a case on hold, even a nurse who can determine the answer from the source must wait for reanalysis to meet the conditions or for a physician to decide.

## Future option for automatic system approval (not implemented)

This version requires a human signature on every case. Consider future automatic approval only for policy editions explicitly authorized by the deploying organization, when the document and cost requirements above hold and validated rules independently verify every criterion. An AI recommendation alone would be insufficient. Audit the decision maker `system`, rule version, policy edition, document version, citations, and outcome. Route insufficient evidence or failed verification to a human. Keep denials and partial approvals manual.
