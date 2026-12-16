# API and worker responsibilities

At [intake](case-lifecycle.md), the API records the case and analysis request. The worker processes requests in sequence. Each recommendation shown to users links to the version of the documents used.

See the [five workflow entry points](README.md) for sequencing and branching. The API validates requests and permissions. The worker manages asynchronous processing. Individual services handle decisions, retrieval, and persistence. Copilot implements the tools used to answer questions.

```mermaid
sequenceDiagram
    participant A as Intake API
    participant D as DB
    participant W as Worker
    participant R as Physician and review API
    A->>D: Record case, documents, and analysis request
    W->>D: Claim request and read documents for the target version
    W->>W: Select policy, retrieve, assess, and verify citations
    W->>D: Recheck ownership and version before saving analysis
    R->>D: Read current results and evidence
    R->>D: Save signature, decision status, and audit record
```

- [`process_once()`](../../backend/app/workers/processor.py#L24) processes one analysis request. [`snapshot_job()`](../../backend/app/workers/case_analysis.py#L19) gathers the case and documents through the target version.
- [`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) returns a recommendation and its evidence. [`finish_job()`](../../backend/app/workers/case_analysis.py#L71) discards stale results and links the current analysis to the case document version.
- [`decide()`](../../backend/app/workflows/case_decision.py#L14) checks only recommendations and signatures for the same version. If documents change after analysis, the system rejects signatures for the old version.
- [Policy PDF extraction](policy-extraction.md) runs as a separate job. Distinguish the case document version, the policy edition, and the revision number of a draft being edited.

[Client questions, code, and tests](client-qa.md)
