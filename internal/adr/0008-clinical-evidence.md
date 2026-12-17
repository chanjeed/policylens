# ADR 8. Retrieving and reranking clinical evidence

## Prototype Decision

**Status** — Accepted for synthetic trials only on 2026-12-13. Demo and production defaults are unchanged.

To help reviewers locate evidence quickly, retrieve with MedCPT Query Encoder and Article Encoder, combine results with lexical rankings, and rerank the top six with MedCPT Cross Encoder. Pass the top four to the existing review process with citation validation. Limit candidates to masked clinical records. Policy selection, policy text ranking, and authority to issue information requests remain unchanged.

~~~mermaid
flowchart TD
    A["Masked records for this case"] --> B["BM25 keyword ranking"]
    A --> C["MedCPT vector ranking"]
    B --> D["Merge rankings and keep six passages"]
    C --> D
    D --> E["MedCPT Cross Encoder"]
    E --> F["Top four passages for review and citation checks"]
~~~

![Clinical summary with a source link to page 1](../../docs/user-manual/screens/excerpt.png)

*Synthetic prototype case.* Open **Source · p. 1** to verify the excerpt against the original page. This example illustrates citation navigation only.

### Comparison and rationale

![Reranking improved first results from 27 to 39 of 60 and Recall@4 from 87.5% to 92.5%](assets/ranking.svg)

We evaluated 12 synthetic English cases of 10 pages each. We scored 60 questions with known answers and used 12 without evidence for timing only. Each configuration ran once on an Apple M4 Pro CPU. See the [results, model versions, and reproduction steps](../design/ai-design.md#clinical-evidence-retrieval--2026-12-13) and [evaluation fixtures](../../backend/evals/retrieval_cases.py).

| Fusion with BM25 | Correct at rank 1 | Recall@4 | nDCG@4 | Median ms | p95 ms | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|---:|
| MiniLM | 30/60 | 87.50% | .7162 | 13.55 | 16.74 | 405 |
| BGE | 30/60 | 85.83% | .7125 | 25.23 | 32.11 | 432 |
| MedCPT | 27/60 | 87.50% | .7004 | 54.30 | 62.98 | 1012 |
| MiniLM + reranking | 39/60 | 87.50% | .7767 | 43.31 | 72.76 | 626 |
| BGE + reranking | 39/60 | 89.17% | .7861 | 51.73 | 67.43 | 793 |
| MedCPT + reranking | 39/60 | 92.50% | .8085 | 78.22 | 90.00 | 1350 |

All reranked configurations tied at rank one. We prioritized ranking multiple relevant passages highly and selected the best nDCG@4. MedCPT vector retrieval alone had the highest Recall@4 at 93.33%, with 27 correct first results. Consider MiniLM with reranking when memory is limited.

### Review interface checks

Using temporary SQLite storage, the Docker worker called the actual models on the host over standard input and output. Local Qwen2.5 7B handled generation. Using Playwright and the validation API, we opened citations and evidence pages in the physician view and fetched the linked masked PDF in the same session.

For a seven-page synthetic MRI packet, each of three criteria retained four of six candidates. The model misread a request name alone as a negative. We routed request criteria without explicit negative evidence back to manual review and verified the change on another case. In the nurse view, we selected two missing items and checked AI generation, editing, the restriction on sending before approval, and preview clearing after selection changes. We did not save or issue a request.

All 118 backend checks passed. Interface checks excluded model execution inside the standard Compose image and a production-like database configuration.

### Operations and reassessment

Use the same model versions and `POLICYLENS_EMBED_BACKEND=medcpt` in the API and worker. Set `POLICYLENS_RERANKER=medcpt` on the worker. Follow existing job retry and manual review procedures if reranking fails. Unset both options and restart to reuse the old index.

Questions within a case are correlated. Before choosing defaults, reassess unseen policies, long documents and OCR, false citations without evidence, PostgreSQL full-text search, concurrent load, and review interface latency. Timings exclude OCR and LLM generation.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Use OpenSearch for BM25 and MedCPT vector retrieval over masked records, followed by the MedCPT Cross Encoder. Isolate clinical records from the policy index and filter by authorized case and document version before retrieval. Keep citation validation against the source page. The proposal adds index synchronization and model memory costs. The trial below did not benchmark OpenSearch.

### Production validation criteria

Repeat the comparison on unseen policies, long OCR packets and questions without supporting evidence. Check false citations, cross-case isolation, p95 review latency and memory under concurrent load.

### Migration strategy

Compare shadow results against the existing six-to-four pipeline. Switch only after verifying document versions and citation targets. Restore the previous backend and index together on regression.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
