# ADR 2. Job delivery

## Prototype Decision

**Status** — Accepted.

Persist jobs with case receipt in PostgreSQL so a committed case cannot lose its scheduled work. Workers use leases, bounded retries and idempotent writes keyed by case, job type and document version. Polling competes with review queries.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Use a managed message queue with a transactional outbox. Write the outbox entry with the case, then publish a job identifier after commit. Preserve idempotency across redelivery and isolate exhausted retries in a dead-letter queue. This reduces database polling but adds a publisher and broker to operate.

~~~mermaid
flowchart TD
    A["One database transaction"] --> B["Case record"]
    A --> C["Outbox entry"]
    C -->|After commit| D["Publisher"]
    D --> E["Managed queue"]
    E --> F["Worker"]
    F -->|Success| G["Save result once per job and version"]
    F -->|Retry available| E
    F -->|Retries exhausted| H["Dead-letter queue"]
~~~

### Production validation criteria

Interrupt publishing after delivery and before acknowledgement. Verify no lost jobs, duplicate outcomes or stale document writes. Compare backlog recovery, lock waits and cost with database polling.

### Migration strategy

Route one job type at a time through the outbox. Reconcile published and completed IDs before switching dispatch back to PostgreSQL.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
