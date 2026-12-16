# What would change for production?

**Proposed Azure deployment · Release on hold.** The design separates intake from document processing so the team can scale them independently. The deployment and recovery procedures still need testing.

![Proposed Azure deployment with separate application, worker, queue, document storage and model access](assets/proposed.png)

| Proposed target | How to verify it |
|---|---|
| 20,000 requests per day | Test a threefold peak over an eight-hour intake window, about 2.08 requests per second. Include long faxes and measure queue delay. |
| 8 seconds for 95% of live Copilot answers | Measure from question to displayed answer. Report timeouts separately. One synthetic queue query took nearly five minutes. |
| 99.9% availability | Simulate an outage and check receipt continuity, urgent reviews and reconciliation of delayed cases. |

### How would a model outage affect reviewers?

The production design includes a **circuit breaker** for Copilot and background analysis. It still needs implementation and testing.

| During an outage | During recovery |
|---|---|
| Pause calls to the affected model. Keep intake, queueing, deadline tracking and manual review available. Show reviewers when AI assistance is unavailable. | Test the model with synthetic requests. Restore traffic gradually and process delayed cases in deadline order. Check that every affected case is accounted for. |

An alternate model would require clinical and privacy approval. Human reviewers retain decision authority. The targets remain open for discussion.

[Capacity and safety checks, pages 10–11](../01-presentation/PolicyLens_Presentation.pdf#page=10) · [Current deployment](architecture.md)
