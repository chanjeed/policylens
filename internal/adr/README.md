# Architecture decisions

Accepted applies only to the stated prototype scope. Proposed recommendations require validation and customer approval before rollout.

| ADR | Prototype decision | Production proposal |
|---|---|---|
| [1. Deployment boundaries](0001-deployment-boundaries.md) | Modular monolith | Independent container pools |
| [2. Job delivery](0002-job-delivery.md) | PostgreSQL jobs | Managed queue and transactional outbox |
| [3. Policy search](0003-search-engine.md) | Python BM25 and pgvector | OpenSearch hybrid search |
| [4. AI workflow](0004-ai-workflow.md) | Single Python workflow | Durable Python workflow |
| [5. Model connectivity](0005-model-connectivity.md) | Local Ollama | Private endpoint and gateway |
| [6. Review workbench](0006-frontend.md) | Next.js and TypeScript | Enterprise SSO with Entra ID |
| [7. Document OCR](0007-ocr.md) | Tesseract | Managed document intelligence |
| [8. Retrieving and reranking clinical evidence](0008-clinical-evidence.md) | MedCPT synthetic trials | OpenSearch and MedCPT reranking |
| [9. Conditional approval by nurses](0009-nurse-approval.md) | Conditional nurse signature | Organization-specific rules |

[Architecture and trade-offs](../design/architecture.md) · [ADR template](template.md)
