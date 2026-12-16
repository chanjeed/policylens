# M28 demo and submission checklist

**The local demo passed. The supplied seed fixes, independent verification and live CI evidence remain outstanding. The new build is blocked from release.**

The test used application revision `087e985` and [live-review.mjs](../../frontend/tests/live-review.mjs) from the same commit as this report. Chromium connected to the real API, PostgreSQL, worker and Ollama using synthetic cases. A demo account played the physician. Clinical correctness and credential verification were outside scope.

## Ten-minute walkthrough

Follow the [README](../../README.md) to load 20 evaluation policies into an empty isolated database. Confirm model availability. Use fresh synthetic cases to avoid interference from earlier duplicate decisions or completed cases.

| Minutes | Demonstration and checks | Fallback reference |
| --- | --- | --- |
| 0–1 | Explain fax, JSON, reviewer and signer roles, and the data boundary before and after masking. | [Design and ADRs](../design/architecture.md) |
| 1–3 | Submit a fax and matching JSON. Check timestamps, deadlines and duplicate candidates after resubmission. Compare them as intake staff. | [M26 record](milestones.md) |
| 3–5 | Use separate synthetic lumbar MRI case E to check evidence pages, citations, masked PDF and original access. | [Browser test](../../frontend/tests/live-review.mjs) |
| 5–7 | Ask the two questions below. Confirm the final decision is empty, then record a reasoned decision as the physician. | Measurements below |
| 7–9 | Explain denial auditing, deadlines during OCR downtime, prioritized recovery and wait times. | [Recovery](m24-ocr-recovery.json) and [load](m25-timed.json) |
| 9–10 | Explain revision differences, missing live CI and seed evidence, and the new build's security assessment. | [Residual risks](../readiness.md) |

## Issue #4 local revalidation (2026-12-15)

Base revision 9aeea88 included uncommitted changes. All data was synthetic. Identifiers and raw audit records are omitted.

| Scenario | Result and verification |
|---|---|
| Another provider's case | Case access was denied and the audit count increased. After a patient history question, another provider's Copilot history request was denied with one more denial event. |
| Original document access by intake staff | Retrieval was denied and the audit count increased. |
| Nurse attempts denial | HTTP 403 and a denial event. The case remained unchanged. |
| Embedded instructions | A mock model analyzed a synthetic page and required review. Passing the analysis to the worker produced a document_instruction denial event for the case. |
| Access after revocation | A fresh request from an open session returned 401 and increased the denial count. |
| Unauthorized identifier display | A nurse received 403 and a denial event. Physician access succeeded. |

All 59 backend tests passed. Target synthetic identifiers were absent from mock generation and embedding payloads and audits, and from model requests, responses, captured INFO and higher logs and audit details for six patient questions. In-memory analysis and embedding traces excluded private test markers.

Chromium UI tests with a mock API also passed. Sessions without identifier access displayed neither synthetic names nor IDs, and the identifier panel was hidden. Intake staff, providers, system administrators and unauthorized nurses could not see the patient history card.

Run from the repository root. For UI testing, start the local frontend on port 3184 in another terminal.

```sh
(cd backend && .venv/bin/python -B -m pytest -p no:cacheprovider -q --tb=short tests/agents/test_patient_copilot.py tests/privacy/test_privacy.py tests/api/test_api.py tests/observability/test_phase3_telemetry.py tests/api/test_workspace_copilot.py)
(cd frontend && POLICYLENS_UI_URL=http://127.0.0.1:3184 node tests/patient-context.mjs)
```

### Issue #4 live model integration (2026-12-15)

The current backend/app and synthetic materials were mounted read-only. A temporary local API and worker used dedicated SQLite, existing local Ollama (qwen2.5:7b and all-minilm) and Phoenix. Existing case databases remained untouched.

- The [browser test](../../frontend/tests/browser-smoke.mjs) ran against Next.js connected to the temporary API. Chromium confirmed supplemental submission, physician identifier access and hidden cases and identifiers after switching providers.
- The first [document test](../../scripts/check_document_boundary.py) failed because no criteria were registered, leaving no model-call audit. After seeding 20 synthetic criteria with `python -m app.cli.policy_seed --fixtures`, a new case passed. Audits confirmed the model call and rejection of embedded instructions. Review was required and no final decision was recorded.
- One synthetic historical decision was linked to the browser-created case. A nurse asked about history through the real API. Agent mode returned the relevant history without member ID, surname or birth date. Another provider received 404 without history. Copilot recorded one allow and one deny event.
- From 08:36:25 to 08:41:45 UTC, seven strings yielded no case-insensitive substring matches across API, worker, Ollama and Phoenix container logs, captured frontend logs, 211 temporary database audit records and 89 spans in the Phoenix policylens project. The strings covered two synthetic member IDs, surname, date of birth, history rationale, the start of the document instruction and the question. Counts included the initial attempt and indexing, with one ollama.chat and 22 ollama.embed spans.

Results apply only to this local deployment. Live model traffic bodies were not collected. Mock tests above verified payloads. Dedicated Copilot spans, external cloud and production log collection remain unverified.

## Issue #7 representative case Copilot questions (2026-12-15)

The case Copilot API was checked against five questions on page 1 and decision requirements on page 5 of the assignment PDF. [Tests](../../backend/tests/agents/test_copilot_workflow.py) used temporary SQLite and FastAPI TestClient with preanalyzed synthetic records and actual synthetic policy PDFs. Scope excluded OCR, criterion decisions, browser rendering and cross-workspace search.

### Lumbar MRI with three weeks of low back pain

SYN-001 version 1 page 4 specifies the usual pathway of at least six weeks of completed conservative therapy for this episode. Page 5 allows an exception for new or progressive motor deficits. Page 7 requires a therapy summary. Each clinical record was one page. Tests covered duration and exceptions (C2) and documentation (C3), excluding C1.

| Clinical record, page 1 | C2 response | Reviewer action |
|---|---|---|
| Three weeks of pain, treatment duration unknown | unclear | Symptom duration cannot establish treatment duration. Check treatment records and neurological findings. |
| Three weeks of conservative therapy, no new or progressive motor deficit | not_met | Below six weeks with no evidence of an exception. Verify duration. |
| Three weeks of conservative therapy, new motor deficit | met | Confirm the exception and separately review documentation. |

Each response was checked for the policy page and condition, structured clinical citation document ID, page and text, and guidance to verify the therapy summary. C3 remained unclear without asserting that the summary was absent. Cases still required review with no final decision. The first live API run omitted the third case's positive exception finding. The fix displays the saved determination for explicit exception questions alongside missing items.

### Expedited cases at risk of missing a 72-hour deadline

The reference time was 2026-12-15 12:00 UTC. Deadlines fell 72 hours after expedited intake. Responses were compared with synthetic database state for up to 25 open expedited cases overdue or due within 24 hours, ordered by deadline. Delay explanations derive from case status. The system performs no root-cause investigation or automatic reminders.

| Deadline offset | Display and reason | Next action |
|---|---|---|
| 1 second overdue | Under a minute overdue, awaiting provider response | Follow up on outstanding document requests |
| Due now | Due, awaiting review decision | Verify evidence with the assigned clinician |
| 1 second remaining | Under a minute left, awaiting document processing | Check progress and report delays |
| 24 hours remaining | 1,440 minutes left, awaiting second review | Contact the second reviewer |

Excluded cases were expedited requests due in 24 hours and one second, approved cases and standard cases. Nurses and physicians saw the same four cases. Intake staff, both the submitting and other providers, and system administrators received 403 or 404.

### Coverage of the other three questions

| Question | Current support and limitations |
|---|---|
| 60-page summary for nurses | Displays criterion status (met, unmet or unclear) and clinical pages. These short records cannot establish 60-page coverage or timing. |
| Explain the hold on PA-20418 to a provider | [Information requests and responses](../../backend/tests/services/information_requests/test_information_requests.py) show case status and requested documents for the provider's organization. Providers cannot use case Copilot directly. Plain-language generation for this case number remains unverified. |
| Draft denial rationale for physician editing and signature | Reviewers can consult unmet criteria and citations. See measured physician rationale entry and decision below. The complete automated drafting, editing and signing workflow remains unimplemented. |

### Reproduction and results

From backend, run `python -m pytest -q tests/agents/test_copilot_workflow.py` for mocked model responses. Live testing requires the demo configuration, authenticated OpenAI API and local embeddings. Prefix the same command with `POLICYLENS_LIVE_ISSUE7=1` (metered billing). Using gpt-6-luna on 795f2a9 plus these changes, 3/4 passed initially and 4/4 after the fix. The offline backend suite passed 556 tests and skipped six local-model tests and one optional PDF test. A single live pass cannot establish reproducibility.

## Browser and audit measurements

Prepare Playwright and Chromium and run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node frontend/tests/live-review.mjs` from the repository root. Match the port to the running UI. This creates a synthetic case and records a final decision.

- Synthetic intake `REVIEW-5c6427d3` had a 72-hour expedited deadline. Results were met, met and unclear. Checks covered the treatment-duration citation on page 1, masked documents and physician download of the original.
- “What is missing for this lumbar MRI?” returned guidance to verify the conservative therapy summary. Recorded intent was `case_evidence`.
- “Which expedited cases are at risk?” showed results for expedited cases due within 24 hours. Recorded intent was `expedited_risk`. The test checked query type and answer text. See M13 for time boundaries.
- Both questions left the AI recommendation at `pend_for_review` with no final decision. The demo physician entered a reason and confirmed a synthetic denial. The decision panel closed and history updated. Deadline, document version and AI recommendation stayed unchanged. The single decision event recorded role `physician`, rationale present, document version 1, policy version 1 and two citations. The raw rationale is omitted.

## Assignment PDF evidence map

| Requirement | Assessment and evidence |
| --- | --- |
| p. 5 intake, OCR, duplicates, deadlines and review queue | [M26](milestones.md) checked image faxes and portal JSON, a fresh database, generated documents, supplemental submissions, deadline ordering and duplicate merging. |
| pp. 2 and 5 PHI and access | [API tests](../../backend/tests/api/test_api.py) denied other-provider access, intake access to originals, nurse denial, revoked sessions and unauthorized identifiers, verifying each audit increase. [PHI tests](../../backend/tests/privacy/test_privacy.py) checked direct identifiers in model and embedding inputs and audits. Synthetic cases only. |
| p. 2 embedded instructions | `docker compose exec -T api python - < scripts/check_document_boundary.py` used a live model. Embedded approval instructions were rejected with a denial audit, mandatory review and no final decision. |
| pp. 3 and 5 policy search, citations, decisions and chat | Published 20 policies. Both questions and the physician decision passed. [Core tests](../../backend/tests/services/cases/test_core.py) verified a different physician's second review on high-cost cases. Accuracy comes from [200 synthetic cases](m21-clinical.json) on an older version. Generalization to this version or physician labels remains unverified. |
| pp. 2 and 5 evaluator seed | Awaiting receipt. M16 requires a fix report and independent verification separately from the [M20 dependency assessment](m20-security.md). |
| pp. 3 and 5 release checks | [Workflow](../../.github/workflows/release.yml) and [M22 local results](m22-local.json) verified failure and success for all three gates on an older version. Live CI URLs, blocked promotion and rerun evidence remain pending. [90 M26 build rows](m27-scope.json) fall outside VEX scope. |
| pp. 3 and 5 recovery and performance | [Outage](m23-ocr-outage.json), [recovery of the same two cases](m24-ocr-recovery.json) and [phase P95](m25-timed.json) cover a brief outage and small load. Production peaks, 200 pages, availability and 15-minute rollback remain unverified. |
| p. 6 documentation | [Design, trust boundaries and ADRs](../design/architecture.md), [scope, exceptions, risks and owners](../readiness.md), [release procedure](../engineering/release-evidence.md), [setup](../../README.md) and [data generation](../../dataset/README.md). |
