# ADR 5. Model connectivity

## Prototype Decision

**Status** — Accepted.

Use a shared model adapter with local Ollama and Qwen2.5 7B as the default chat model. Local inference keeps inputs on the host but depends on available hardware. Track model, prompt and embedding versions for reproducibility.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Route masked inputs through a model gateway to an approved private inference endpoint. Restrict routing to approved destinations and preserve version metadata. Dedicated capacity adds operational cost. External services require payer review of configuration, contracts and applicable BAA requirements.

~~~mermaid
flowchart TD
    A["Masked input"] --> B["Model adapter"]
    B --> C["Gateway checks destination"]
    C -->|Approved| D["Private inference endpoint"]
    D --> E["Validate result and record versions"]
    C -->|Blocked| F["Manual review"]
    D -->|Unavailable| F
~~~

### Production validation criteria

Compare criterion agreement, citation validity, p95 latency and cost per case. Test endpoint restrictions, outage handling and recovery without unapproved fallback.

### Migration strategy

Replay synthetic cases through the adapter, then roll out an approved endpoint by cohort. Restore the previous approved endpoint or use manual review during outages.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
