# Who can see the original record?

**Prototype · Synthetic case.** In the nurse view below, the document link opens a masked copy. Viewing the original requires a separate permission.

![Nurse document view with the Open masked PDF action and the upload controls](assets/masked.png)

| Boundary | What to check |
|---|---|
| Documents | Intake and text extraction can process originals. Test access with each role, including users outside the provider organization. |
| Model requests | Known identifiers are masked before analysis. Free text and scans can still contain identifying details. Verify the configured destination and its data handling terms. |
| Decisions | Review the signer, document version and evidence. Test access revocation and retention before relying on the audit record. |

**Before using real records**, confirm identity controls, encryption, retention, agreements with service providers and independent privacy testing. The prototype does not establish regulatory compliance.

[Review the safety checks, page 11](../01-presentation/PolicyLens_Presentation.pdf#page=11) · [Trace a request](architecture.md)
