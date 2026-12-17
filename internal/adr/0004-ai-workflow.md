# ADR 4. AI workflow

## Prototype Decision

**Status** — Accepted.

Python coordinates intake, matching, analysis and signature. A single analysis workflow uses authorized read tools. Application code checks types, allowed values and citations and owns transitions and permissions. Complex cases can still require manual review.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Keep Python orchestration and persist per-stage progress against the document version. Resume interrupted work from a verified checkpoint. This adds state management but supports long reviews. Evaluate LangGraph or A2A only if multiple agents measurably resolve more deferred cases.

~~~mermaid
flowchart TD
    A["Resume interrupted analysis"] --> B{"Checkpoint matches current document?"}
    B -->|Yes| C["Resume next stage"]
    B -->|No| D["Restart with latest document"]
    C --> E["Validate output and citations"]
    D --> E
    E -->|Valid| F["Human review and signature"]
    E -->|Invalid| G["Hold for manual review"]
~~~

### Production validation criteria

Interrupt each stage, replace a document and resume. Verify stale results cannot reach signature, retries cannot duplicate decisions and reviewers can continue during outages.

### Migration strategy

Introduce versioned checkpoints for new cases. Finish existing cases on their original workflow and disable checkpoint resumption if reconciliation fails.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
