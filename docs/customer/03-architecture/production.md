# What would change for production?

**Proposed Azure deployment · Release on hold.** The design separates intake from document processing so the team can scale them independently. The deployment and recovery procedures still need testing.

![Proposed Azure deployment with separate application, worker, queue, document storage and model access](assets/proposed.png)

| Proposed target | How to verify it |
|---|---|
| 20,000 requests per day | Test a threefold peak over an eight-hour intake window, about 2.08 requests per second. Include long faxes and measure queue delay. |
| 8 seconds for 95% of live Copilot answers | Measure from question to displayed answer. Report timeouts separately. One synthetic queue query took nearly five minutes. |
| 99.9% availability | Simulate an outage and check receipt continuity, urgent reviews and reconciliation of delayed cases. |

Clinical, privacy and operations leads would need to approve the evidence before rollout. The targets remain open for discussion.

[Capacity and safety checks, pages 10–11](../01-presentation/PolicyLens_Presentation.pdf#page=10) · [Current deployment](architecture.md)
