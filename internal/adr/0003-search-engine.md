# ADR 3. Policy search

## Prototype Decision

**Status** — Accepted.

Combine Python BM25 lexical ranking with pgvector cosine similarity. Apply service code, line of business and applicability filters before ranking. This keeps policy data close to case processing but shares database capacity. PostgreSQL full-text search is a comparison baseline.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Use OpenSearch hybrid search for published policies. Combine BM25 and vector rankings under the same filters. Keep PostgreSQL authoritative for editions. Independent scaling and vocabulary tuning come at the cost of synchronizing indexes. [ADR 8](0008-clinical-evidence.md) covers patient evidence separately.

~~~mermaid
flowchart TD
    A["Published policy editions"] --> B["Filter by service, business line and applicability"]
    B --> C["OpenSearch BM25"]
    B --> D["OpenSearch vector search"]
    C --> E["Combine rankings"]
    D --> E
    E --> F["Policy passages with edition references"]
~~~

### Production validation criteria

Compare identical editions, filters and queries against the prototype and PostgreSQL full-text search. Check applicable edition, Recall@k, citation accuracy, indexing lag and p95 latency under concurrent intake.

### Migration strategy

Build a versioned index, verify counts and compare shadow queries before switching reads. Revert to the previous verified index on mismatch. Suspend recommendations if no current edition can be verified.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
