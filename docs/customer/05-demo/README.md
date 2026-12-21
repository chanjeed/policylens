# Reviewing a recommendation

Open a case as a nurse or physician. Check the policy and evidence for the current document version. The final decision appears separately under **Human review**.

| Heading | What it means |
| --- | --- |
| AI recommendation | Model generation was recorded for this document version. Verify the citations and clinical reasoning. |
| Manual review required | No model generation was confirmed. Check the documents and applicable policy directly. |

## Ten-minute walkthrough

| Time | What to show |
| --- | --- |
| 0–1 min | Use slides 2–4 of the [presentation](../01-presentation/PolicyLens_EN.pdf) to explain the queue and the cost of missing evidence. |
| 1–3 min | Use slides 6–9 to trace a document through masking, retrieval and human review. Identify which production services are still proposed. |
| 3–8 min | Show the live queue and the review steps below. Ask Copilot which documents are missing and which cases are nearing their deadlines. Check the sources and permissions. |
| 8–9 min | Use slide 10 for the historical 200-case trial. Explain that the later local regression check used a different model and reused examples. |
| 9–10 min | Summarize release limits, the remaining security verification and what happens when evidence is absent. |

## Live review

1. For lumbar MRI, compare the treatment history in the clinical note with the policy's separate documentation requirements. Open the cited page and confirm what is actually present before requesting more information.
2. For a high-cost request, inspect the first physician's decision. If no decision has been signed, demonstrate that step first. A different physician can then review the evidence independently when a second signature is required.
3. For an incomplete FHIR request, check the **Manual review required** heading and inspect the attachments.

The [user manual](../04-user-guide/PolicyLens_User_Manual.pdf) and recorded examples illustrate earlier workflows. Screenshots and recordings may show prepared decisions or older labels. Use the current case history to verify the live state. A Copilot response or draft letter has its own generation history and does not establish how the recommendation was produced.
