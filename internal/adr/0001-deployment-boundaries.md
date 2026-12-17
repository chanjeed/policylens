# ADR 1. Deployment boundaries

## Prototype Decision

**Status** — Accepted.

FastAPI and a separate worker share a modular Python application and PostgreSQL. Case finalization and audit writes share one transaction. OCR and inference run outside the API process. A shared schema requires discipline around module boundaries.

![Single Docker host with a shared database and separate worker](../../docs/customer/03-architecture/assets/current.png)

Follow the worker’s polling arrow to PostgreSQL. The API can accept another case while the worker processes the previous one.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Run the API and workers in independently scaled container pools. Scale API replicas on request latency and workers on queue age. Keep transactions local to PostgreSQL. Microservices would add network and consistency costs before distinct ownership or load warrants a split.

~~~mermaid
flowchart TD
    A["Reviewers"] --> B["API containers"]
    B --> C[("PostgreSQL")]
    C --> D["Job dispatch"]
    D --> E["Worker containers"]
    E -->|Results| C
    L["Request latency"] -.->|Scale| B
    Q["Queue age"] -.->|Scale| E
~~~

![Azure reference deployment with separate web and background containers](../../docs/customer/03-architecture/assets/proposed.png)

In this Azure example, compare the Web / API replicas with the separate agent orchestrator. The external OpenAI route shown is an alternative. [ADR 5](0005-model-connectivity.md) recommends a private endpoint.

### Production validation criteria

Stall inference under peak intake. Verify intake and deadlines continue and each signature has exactly one audit record.

### Migration strategy

Deploy the same application version in both pools. Shift jobs gradually and drain workers before reverting to the previous image.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
