# Proposed PolicyLens architecture

[Adoption and phased rollout](business.md#policylens-adoption-decision) · [Business KPI and ROI assumptions](business.md#measuring-review-outcomes-and-costs) · [Production architecture, incident response and recovery proposals](production-plan.md)

See the [business design](business.md#policylens-business-design) for workflows, user roles, user stories and review screens.

The [multi-agent proposal](ai-design.md#proposed-multi-agent-design-for-policylens) addresses assignment requirement 2. Python coordinates five roles and asks the policy and clinical agents to revisit only unknown criteria. The current prototype uses a single analysis workflow.

This proposal covers prior authorization for US health insurers. The queue and case details take users from receipt to reviewer signature. **The UI uses Next.js and TypeScript. FastAPI, a separate worker and PostgreSQL jobs handle asynchronous processing. Tesseract is a replaceable OCR engine. Production policy search depends on a comparison of PostgreSQL and BM25.** The AI workflow, model environment and deployment scope remain under consideration. Confirm approval authority, deadline exceptions and production model hosting with the customer. Performance figures below are assignment targets or design estimates. [Assignment](../../AI-Powered_Prior_Authorization_Copilot.pdf)

## 1. Recommended architecture

FastAPI and the worker share business logic organized into modules for intake, cases and deadlines, policies and evidence, review decisions and auditing. Separate processes let intake, the queue and deadline tracking continue when OCR or inference stalls. AI evaluates review criteria. Application logic controls case transitions, authorization, deadlines and final decision recording.

~~~mermaid
flowchart LR
    IN["Fax image PDF / Portal JSON / FHIR"]
    UI["Review workbench<br/>Queue and case details"]
    ID["Authentication<br/>Fixed development accounts / Entra ID in production"]
    subgraph P["Protected area containing identifiable originals"]
      API["FastAPI<br/>Intake, deadlines, review and audit"]
      PG["PostgreSQL<br/>Cases, jobs and final decisions"]
      DOC["Private document storage<br/>Originals and OCR output"]
      OCR["Worker preprocessing<br/>OCR and identifier masking"]
    end
    subgraph M["Masked data processing"]
      AI["Worker analysis and Copilot"]
      SEARCH["Policy search adapter<br/>Compare PostgreSQL and BM25"]
      MODEL["Restricted model endpoint<br/>Proposed dedicated production environment"]
    end
    IN --> API
    UI --> API
    ID --> API
    API --> PG
    API --> DOC
    PG --> OCR
    DOC --> OCR
    OCR -->|"Required pages with identifiers removed"| AI
    API -->|"Authorized, masked question"| AI
    AI --> SEARCH
    AI --> MODEL
    AI -->|"Assessments, citation references and analysis version"| PG
~~~

The protected area contains originals, OCR output and the operational database. The masked area represents an access boundary. The initial design separates PostgreSQL policy indexes and operational tables by schema and privileges. The model has no database or document storage credentials. Displaying an original requires case, role and field authorization.

| Area | Proposed prototype | Proposed production additions |
| --- | --- | --- |
| Review UI | Next.js and TypeScript for the queue, case details and embedded chat. | Entra ID, reviewer assignments and a provider case status page. |
| API and data | FastAPI, Pydantic, SQLAlchemy, Alembic and PostgreSQL. OpenAPI defines the UI contract. | Scale horizontally on Azure Container Apps. Test high availability and recovery on Azure Database for PostgreSQL. |
| Intake and documents | Fax image PDFs, portal JSON and [FHIR R4 requests](../engineering/api-endpoints.md#fhir-submissions). Use a replaceable Tesseract adapter. Store original bytes and durable jobs in PostgreSQL. | Integrate fax servers, test authentication and PAS conformance with real EHRs, configure private Azure Blob Storage connectivity, and agree on retry and idempotency contracts. Measure wait times and DB load before splitting jobs or adding a queue service. |
| Policy search and AI | Compare PostgreSQL full-text search plus pgvector with BM25 plus vector search. Validate structured output with Pydantic. Use public and synthetic data. | Choose search based on results. Design audited policy publication and rollback. Evaluate accuracy, load and operating costs before selecting model hosting. |
| Integration and monitoring | Stub eligibility checks. Authorize code, policy and case history tools. Authentication and notification delivery may be simulated. Validation scripts measure each stage. Continuous monitoring is unimplemented. | Add eligibility inquiries, notification delivery, alerts, on-call coverage, recovery procedures, private networking, key management, retention and deletion policies. |

The minimum prototype path includes fax and portal submissions, at least ten medical policies, two Copilot questions and a role-validated final decision. FHIR also accepts single-service prior authorization requests and maps them to the same case and analysis jobs. For the assignment's fax and portal duplicate test, prepare a synthetic pair without an external number, matching on member, provider NPI, service, date of service and diagnosis. Existing cross-channel duplicate fixtures cover portal and FHIR. [Implementation scope](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=5) · [Dataset](../../dataset/README.md) · [Request fixtures](../../dataset/pa_requests/README.md)

## 2. Workflow and data boundaries

Store one additional information request per case and document version in `information_requests`. Intake drafts are optional. Clinical drafts are hidden from intake staff. A nurse or physician checks both version and revision before issuing a request. Issuance sets `pended_info`, blocking finalization and preventing older jobs from overwriting the state. When the assigned provider responds, lock the case row and commit the response, attachments, version update and reanalysis job in one transaction. Mask identifiers in the response text and retain it for human review only. Exclude it from model input.

The prototype stores shared policies by version in PostgreSQL's `policy_versions`. Dedicated administration APIs check `manage_policies`. System Admins do not handle cases. The existing worker reads PDF and OCR pages and saves extraction drafts from Ollama. Future analyses use only versions an administrator publishes after checking the original and applicability conditions. Published text and conditions are immutable. Prior analyses remain available. See [Managing the policy library](ai-design.md#managing-the-policy-library) for initial migration and version management.

| Stage | Implementation approach |
| --- | --- |
| Intake and deadlines | Save originals in protected storage, then register the case, submission history and durable job in one database transaction. Acknowledge receipt after commit. If database registration fails after storage, reconcile via resubmission or orphan cleanup. Use a unique submission ID for same-channel retries and [content matching](../engineering/api-endpoints.md#intake-and-duplicate-handling) across channels. Check faxes after asynchronous analysis and retain merged IDs for redirection. Apply migrations through 0008_content_match. Route ambiguous candidates to intake review. Track 72 hours for expedited requests and seven calendar days for standard requests from first receipt. Resubmission and reprocessing preserve that timestamp. |
| OCR and supplementation | Preserve page numbers and record confidence and source for each field. Route low-confidence fields to people and draft specific requests for missing documents. Add follow-up materials as a new submission on the same case and increment the document version. |
| Masking | Run OCR inside the protected area. Supplement Presidio detection with dictionary matching against submission details and identifiers. Convert dates to ages or relative dates. Escalate uncertain results to people. Apply the same boundary to inference inputs, embeddings, chat, tool results and exception logs. Treat document text as data and enforce tool permissions in the backend. |
| Policy matching | Filter policies by service code, line of business and applicability. Combine keyword and dense vector rankings using reciprocal rank fusion (RRF). Retrieve required clinical pages for each criterion. The LLM returns met, unmet or unknown with evidence references. Verify each document, page and passage. Mark unverifiable conclusions unknown. Recommend approval only when evidence supports every criterion. |
| Final decision | Recheck assignment, role and case version on the server at signature. Reserve denial and partial approval for physicians, require second review for high-cost cases and block intake editors from signing their own cases. Require override reasons. Store decision, rationale, policy version, evidence and reviewer atomically. Reject signatures on stale document versions. Preserve a new analysis history entry for any post-decision reanalysis. |
| Audit and revocation | Audit case reads, identifier displays, signatures, permission denials and model calls. Keep raw text and identifiers out of diagnostic logs. Use restricted storage for audits requiring masked prompts. Reauthorize each case, original, history and Copilot API request so revocation applies even with existing sessions or caches. |

Store case status, background processing status, AI recommendation and final decision separately. The queue can then show actual deadlines for expedited cases awaiting documents and cases ready for manual review while AI retries. Core records include cases, submissions and document versions, policy versions and criteria, analysis runs and citations, reviewer signatures and audit events. Bind Copilot history to both case and user and recheck access on every API call. Confirm deadline pauses and urgency changes before production. [Core and privacy requirements](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=1) · [Approval workflow](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3)

The API exposes intake, case listing and status, criteria analysis, chat and final decision operations. Notifications reference the decision after the API finalizes it. Retrieve documents through an authorized API. In production, encrypt data in transit and at rest and give each service least-privilege credentials.

## 3. Key architecture decisions and options

| ADR | Decision and rationale | Trade-offs and reasons to revisit |
| --- | --- | --- |
| 1. Deployment boundaries | Start with a modular monolith and separate worker after considering microservices. Keep case finalization and auditing in one transaction while scaling OCR and AI independently of the API. | Use each module's public operations to limit coupling through the shared schema. Consider splitting services when team ownership or measured bottlenecks become distinct. |
| 2. Job delivery | Adopted. A worker process separate from FastAPI runs durable PostgreSQL jobs. Commit receipt and scheduling together, use leases and bounded retries, and make result writes idempotent by case, job type and document version. | Polling and review queries share a database. Measure queue time, lock waits and pool utilization. If moving to an external queue, use a transactional outbox between database updates and delivery. |
| 3. Search | Select through comparison. Share service code, line of business and applicability filters and test native PostgreSQL lexical ranking against BM25. | PostgreSQL consolidates storage and updates. BM25 adjusts ranking for rare terms and document length. OpenSearch adds a service and index synchronization. Use the common evaluation criteria below to choose a production approach. |
| 4. AI workflow | Specify the sequence of intake, matching and signature in Python. Start with a single analysis workflow and authorized read tools. Check output types, enumerated values and citation references. | Trial multiple agents using LangGraph or A2A within the analysis module when a hypothesis and comparative test address resolution of deferred decisions. Keep state transitions and authorization independent of the model. |
| 5. Model connectivity | Centralize model calls in one adapter and record model, prompt and embedding versions. A private model environment is the leading production proposal. | Compare criteria agreement, citations, P95, cost and operational ownership. External services under a BAA require payer review of contracts and configuration. Restrict even LiteLLM routing to approved endpoints. |
| 6. Frontend | Adopt Next.js and TypeScript. Align React, App Router and types with local conventions. | React with Vite offers a lightweight two-screen prototype. Test Next.js server and browser caching and exclude patient data responses from shared caches. |
| 7. OCR | Use Tesseract in Docker for the prototype. Normalize page numbers, recognized text and OCR confidence metrics. | Degraded images and handwriting affect accuracy. Measure key field extraction on fax samples and refer low-confidence fields for human review. Recalibrate thresholds when changing engines because confidence metrics vary by engine. |
| 8. Clinical evidence ranking | [MedCPT and reranking evaluation](../adr/0008-clinical-evidence.md). Make this selectable for synthetic case review. | Compare top-four coverage, rank and memory consumption. Evaluate independently before changing defaults. |
| 9. Conditional nurse approval | [Signature conditions and future automated approval](../adr/0009-nurse-approval.md). Nurses may verify and approve standard-cost cases with evidence for every criterion and no outstanding issues. | Final decisions require human signature. System approval remains a future proposal. |

Next.js App Router provides built-in conventions for the queue, case details by ID, shared layouts and loading and error states. React with Vite requires assembling these with a router and other components. FastAPI owns authorization and business rules. The two-screen scope assumes no benefit from server-side rendering in the selection decision.

For either AI approach, verify matching from OCR output, insufficient evidence handling, manual continuity during model outages, reprocessing after document changes and authorized final decisions. If LangGraph adds checkpoints, parallel paths and resumption after human review, also test restart from interruption, stale state invalidation after document version changes, branch timeouts and duplicate writes after resumption.

### Production UI and search selection criteria

**The UI uses Next.js and TypeScript.** Use consistent routes, shared layouts, loading states and error handling even if payer and provider views diverge. The workbench uses FastAPI's OpenAPI contract. FastAPI handles case-level access, signatures and auditing. Keep personal data responses out of shared caches and clear browser case data on sign-out or account switching.

**Select the search engine through measurement.** PostgreSQL full-text search with pgvector simplifies deployment and index updates. If search shares the case database, measure its impact on concurrent intake and review. OpenSearch with BM25 and vector search makes medical vocabulary tuning and search load isolation easier. It adds work for policy synchronization, reindexing, version switching and continuity during outages. Verify the version and record count before publishing an index. Record the version used in each analysis. With either design, continue intake and deadline tracking during search outages and show analysis suspension and manual handling status in the workbench.

Hold policy and attachment versions, page segmentation, evaluation cases, metadata filters, embedding model, retrieval count and rank fusion method constant. Compare evidence-page Recall@k, citation faithfulness and criteria agreement. Measure search P95 under concurrent intake and review. Check indexing lag, rollback and intake continuity during outages. If both options meet the predefined quality and performance criteria, prefer the lower operational burden. Choose BM25 for production if quality gains or load isolation justify its overhead.

Prototype candidates include the OpenAI API and a local model. The OpenAI API simplifies structured output experiments and setup but adds external traffic, usage charges and rate limits. A local model keeps inputs on the device but requires additional hardware and quality testing. Local Docker Compose is the preferred prototype environment. Consider a trial Azure Container Apps deployment based on available time and the value of testing cloud authentication and scaling.

Keep new channels within intake adapters, external integrations within tools, and search and model changes within analysis adapters. Add policies through document versions, applicability conditions, criteria data and evaluation cases. Maintain boundaries with Pydantic and contract tests. Manage database changes with Alembic. When releases overlap, apply additive schema changes compatible with the older release first.

## 4. Performance and incident response

- **Load estimates.** At 20,000 requests per day spread over 24 hours, the average is about 0.23 requests per second. Three times that load is about 0.69 requests per second or about 139 pages per second if every request has 200 pages. Measure actual Monday morning peaks and page counts separately. Size OCR workers using measured processing time per page and wait time. Use separate Locust scenarios for normal intake, bursts and 800 concurrent reviewers. Record the test conditions.
- **Load control.** Prioritize approaching deadlines. Configure separate concurrency limits and timeouts for OCR and inference. Cache only published policies with their applicability conditions and versions. Allocate pools so combined maximum API and worker connections fit the PostgreSQL budget. Rate-limit chat with HTTP 429 and process acknowledged cases from the durable queue.
- **Observability.** Trace intake responses, OCR wait and execution, matching and chat with OpenTelemetry. Monitor throughput, error rate, P95 by stage, cases nearing deadlines, backlog and connections in Prometheus and Grafana. Record token counts and estimated cost by model along with cache usage. Omit case IDs from metric labels. Use internal correlation IDs in authorized audit records and traces.
- **Recovery drills.** Simulate OCR and model outages and verify continued intake and SLA queue operation. After a backlog alert, restore a known-good version, identify affected cases by run and input version, and reprocess in deadline order. Reconcile affected, completed and manual review counts. Repeat smoke tests, citation evaluation and leakage checks. Production design targets are rollback within 15 minutes and 99.9% availability. Specify the scope and conditions of prototype measurements separately.

Assignment P95 targets are two minutes for intake and extraction, five minutes for criteria analysis and eight seconds for chat. Report measurement boundaries and sample sizes. Show both intake response time and extraction time including queue waits, even when acknowledgment is fast. [Nonfunctional requirements](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3)

## 5. Incorporating prior feedback into design and evidence

| Feedback topic | Design response | Evidence for submission |
| --- | --- | --- |
| Separation of responsibilities, simplicity and UI clarity | Complete work in two screens and illustrate API, worker and authorization boundaries. | Demonstrate fax receipt through evidence display and human decision. Show the cause of expedited case delays in the queue. |
| Hybrid retrieval, BM25 and reranking | Explain lexical ranking and fix the search method and candidate count for each measurement. | Recall@k, citation faithfulness and latency for lexical, vector and combined search. Measure reranking separately on the same cases if tested. |
| Structured output, rubric evaluation and excessive model calls | Constrain conclusions with typed output and evidence checks. Send only the pages each criterion needs. | Field accuracy, criteria agreement and citation faithfulness across 200 synthetic cases. Review representative examples manually and label whether synthetic ground truth received clinical review. |
| Monitoring, token metrics, load, caching and connection pools | Trace the same case across stages and measure under defined resource limits. | Load conditions, P95, HTTP 429 responses, backlog, DB connections, token counts and estimated costs. Compare with published policy caching disabled. |
| PII handling and clarity | Connect original document storage, model input boundaries and final decision authority across diagrams and demonstrations. | Masking checks, negative authorization and revocation tests, audit events and recovery drill records. |

Sources include cells H3:H10 on “Score card-latest” in the final evaluation workbook and qualitative Capstone feedback on page 25 of the consolidated report. [Final evaluation](<../../Weekly Report/FDE Training Batch 2-- Final Evaluation to SBOAI (Batch 2).xlsx>) · [Consolidated report](<../../Weekly Report/FDE Training -Batch 2- Consolidated Report.pdf#page=25>)

### Release decision

| CI gate | Minimum checks |
| --- | --- |
| Functionality | Use pytest and TestClient to verify fax, portal and FHIR intake, resubmissions, supplementary materials, deadlines, review signatures and audit consistency. |
| Security | Run Bandit, dependency and secret checks. Verify masking, role and case scope, identifier display, revocation and isolation of instructions embedded in documents. For seeded issues, retain findings, root causes, fixes and regression evidence. |
| Clinical safety and AI quality | Use pytest and DeepEval to check criteria agreement, citation faithfulness, extraction accuracy, PHI leakage and prevention of AI denial. Assignment targets are at least 90% extraction accuracy, at least 80% criteria agreement, zero unmasked identifier leaks and zero automated denials. Set numerical citation thresholds after customer agreement and an initial baseline. |

For each gate, retain a failing run that blocks staging promotion and a passing run after remediation. Record the dataset, policy version and model version. Reserve a separate holdout if evaluation cases inform improvements. Demonstrate “What are the lumbar MRI criteria and which documents are missing?” and “Which cases risk missing the 72-hour deadline, and why?” Evaluate the prototype with synthetic and public data. Link release notes, residual risks and unverified nonfunctional requirements to evidence. [Gates and recovery](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3) · [Submission evidence](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=6)
