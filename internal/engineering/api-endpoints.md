# PolicyLens API endpoint guide

This guide covers the PolicyLens FastAPI implementation from intake through the reviewer's final decision. All examples use local synthetic data. Never use real patient information.

- [Getting started](#getting-started)
- [Endpoints and permissions](#endpoints-and-permissions)
- [Intake and duplicate handling](#intake-and-duplicate-handling)
- [Reviewing cases and updating documents](#reviewing-cases-and-updating-documents)
- [Information requests and responses](#information-requests-and-responses)
- [RAG assessments and Copilot](#rag-assessments-and-copilot)
- [Final decisions and audit](#final-decisions-and-audit)
- [Troubleshooting](#troubleshooting)

## Getting started

| Destination | Default Compose settings | Example local test ports |
|---|---|---|
| Review UI | [localhost:3000](http://localhost:3000) | [127.0.0.1:33127](http://127.0.0.1:33127) |
| API base URL | `http://localhost:8000` | `http://127.0.0.1:38127` |
| Swagger UI | [API specification](http://localhost:8000/docs) | [Test specification](http://127.0.0.1:38127/docs) |
| OpenAPI definition | [openapi.json](http://localhost:8000/openapi.json) | [Test openapi.json](http://127.0.0.1:38127/openapi.json) |

Follow the [startup instructions](../../README.md#run-locally). The UI calls FastAPI through `/api/` on the same host. The examples below connect directly to the API.

**Start with an existing case to inspect RAG results.** Check citations against source pages without starting a new analysis. Run the example from the repository root with Python 3 and `httpx`. Keep session cookies in memory only.

```python
import httpx

base = "http://127.0.0.1:38127"  # Default: http://localhost:8000
with httpx.Client(base_url=base, timeout=15, trust_env=False) as api:
    print(api.get("/api/health").raise_for_status().json())
    api.post("/api/session", json={"account": "nurse"}).raise_for_status()
    cases = api.get("/api/cases").raise_for_status().json()["cases"]
    for case in cases:
        if case.get("service_code") != "SYN-SVC-001":
            continue
        path = "/api/cases/" + case["id"]
        review = api.get(path + "/criteria").raise_for_status().json()
        if not review["criteria"]:
            continue
        print(case["id"], review["policy"])
        for criterion in review["criteria"]:
            print(criterion["criterion_id"], criterion["status"])
            citation = criterion["citation"]
            if citation:
                print(citation["text"])
                print(f'{path}/documents/{citation["document_id"]}#page={citation["page"]}')
        answer = api.post(path + "/copilot", json={"question": "What documents are missing for the lumbar MRI?"})
        print(answer.raise_for_status().json()["answer"])
        break
    else:
        print("No assessed lumbar MRI case in the list. See the intake steps below.")
```

The PDF paths also require authentication. Sign in as a reviewer on the same host and open **Policy & evidence → Evidence · p. 1** in the case details, for example. The browser and Python client use separate sessions. Views and questions generate audit records.

### Registering a new synthetic case

Run the [demo generator](../../scripts/prepare_demo.py) with `python scripts/prepare_demo.py --variant E` to create `.artifacts/demo/portal.json` and `fax.pdf`. Use the next example only in a dedicated test environment because it registers a submission.

```python
from pathlib import Path
import json
import httpx

base = "http://127.0.0.1:38127"
with httpx.Client(base_url=base, timeout=30, trust_env=False) as api:
    api.post("/api/session", json={"account": "provider"}).raise_for_status()
    payload = json.loads(Path(".artifacts/demo/portal.json").read_text())
    response = api.post("/api/intakes/json", json=payload).raise_for_status()
    case = response.json()
    print(response.status_code, case["id"], case["document_version"], case["due_at"])
```

`202 Accepted` confirms intake. A separate worker reads the documents, retrieves the applicable policy and clinical evidence, and assesses each criterion. Run the first example again after processing. For a specific case, use the intake response `id` in `/api/cases/{case_id}/criteria`. In synthetic variant E, expect `met` for the lumbar MRI order and conservative treatment, and `unclear` for the attached treatment summary. The physician's final decision is still pending.

## Endpoints and permissions

The tables describe the current demo. ○ means allowed, × means denied, and △ limits providers to their own provider ID. For intake fax previews, △ indicates field-level restrictions. Case status and document version may prevent updates even where access is allowed. Each HTTP method and path pair counts as one operation.

### Connectivity and authentication

| Method | Path | Success | Description |
|---|---|---|---|
| GET | `/api/health` | 200 | Check API and database connectivity and demo authentication status without signing in |
| GET | `/health` | 200 | Alias for the same handler, omitted from OpenAPI |
| POST | `/api/session` | 200 | Sign in with a demo account and set a cookie |
| GET | `/api/session` | 200 | Check the current account, role and permissions after signing in |
| DELETE | `/api/session` | 200 | Sign out. A valid session revokes all sessions for the same demo account |
| GET | `/api/operations/quality` | 200 | System Admin only. Retrieve synthetic evaluation history, selected results and comparisons. Use the optional `run_id` to select a run |

A sample `GET /api/health` response is `{"status":"ok","demo_accounts":true}`. This check does not establish worker availability, OCR success or model connectivity.

`POST /api/session` accepts `{"account":"nurse"}`. Set `POLICYLENS_DEMO_ACCOUNTS=1` to enable demo authentication. The signed HttpOnly session cookie expires after eight hours, and the server checks for revocation. Keep cookie values out of logs and shared documents.

`GET /api/operations/quality` returns `history` (latest 20 runs), `selected` (chosen evaluation) and `comparison` (differences from the baseline specified at import). With no imports it returns an empty array and two nulls. This endpoint cannot launch evaluations. See the [evaluation instructions](../../backend/evals/README.md) for registration.

```json
{
  "account": "nurse",
  "role": "nurse",
  "capabilities": ["upload", "review_documents", "copilot", "retry_analysis", "approve_clear"]
}
```

| Role | Login `account` | Notes |
|---|---|---|
| Provider | `provider`, `other-provider` | Limited to `provider-demo` and `provider-other`, respectively |
| Intake | `intake` | Can correct intake information |
| Nurse | `nurse` | Reviews masked documents and criteria and may approve eligible cases |
| Physician | `physician`, `second-physician` | Both have the physician role. A different account can perform the second review |
| System Admin | `systemadmin` | Manages shared policies. No case or intake API access |

### Managing shared policies

Requires the `systemadmin` account's `manage_policies` permission. Paths are relative to `/api/policies`. Each edition has a UUID `id` separate from the business policy ID.

| Method | Relative path | Success | Operation |
|---|---|---|---|
| GET | Base | 200 | List all editions |
| POST | Base | 202 | Upload multipart `source` (cms, public or synthetic) and `file` (PDF) |
| GET | `/{id}` | 200 | Get status, settings, extracted pages and history |
| GET | `/{id}/pdf` | 200 | View the original |
| PUT | `/{id}` | 200 | Save the draft `definition` |
| POST | `/{id}/retry` | 202 | Retry failed extraction |
| POST | `/{id}/search` | 200 | Search this edition's pages with `query` |
| POST | `/{id}/publish` | 200 | Publish or reinstate with `confirmed: true` after human review |
| POST | `/{id}/retire` | 200 | Remove a published edition from search |

Send the latest `revision` in JSON when saving, retrying, publishing or retiring. Conflicts return 409. Invalid criterion pages or inputs return 422. See the [Bruno tests](../../backend/tests/bruno/README.md) and [management guide](../design/ai-design.md#managing-the-policy-library).

During extraction, list and detail responses include `extraction_started_at`, `extraction_stage` (reading / analyzing / retrying) and `extraction_stage_started_at`. Times use UTC. With at least three successful runs, `estimated_duration_seconds` gives the median of up to ten recent successes. During classification, `extraction_batch` starts at one and `extraction_batch_count` gives the planned number of submissions. Each batch gets `extraction_timeout_seconds` equal to 600 seconds divided by the planned count, rounded down. A timeout triggers one retry.

In drafts based on candidates, `definition.criteria[]` holds the original text, page and classification (`category`). `definition.review_summary` reports pages scanned, candidates, unclassified items, total batches and batches skipped due to the cap. Reviewers can inspect unclassified items even after classification fails. Save the chosen criteria and metadata without classification or summary fields. Publishing candidates directly returns 422.

Edition details include `index_status` (inactive / queued / building / retrying / ready). Searches using a published edition's saved index return `Hybrid · saved index` in `mode`. Building the index alone leaves the administrator's `revision` unchanged.

### Case workflow API

All endpoints require authentication. `{case_id}` is the intake response `id` and `{document_id}` is the document `id`. Both are UUIDs. Bodies use JSON unless otherwise specified.

Case summaries, details and JSON/FAX receipts return a read-only `case_number` such as `PA-0001046`. FHIR ClaimResponse carries it in `identifier[0].value`. Links and API paths still use the case UUID. Provider references stay in `external_id`. Intake details include `duplicate_case_numbers`, keyed by the UUIDs in `duplicate_candidates`.

| Method | Path | Success | Provider | Intake | Nurse | Physician | Purpose |
|---|---|---|:---:|:---:|:---:|:---:|---|
| POST | `/api/document-requirements` | 200 | ○ | ○ | × | × | Look up required document types by plan and service before submission |
| POST | `/api/intakes/json` | 202 | △ | ○ | × | × | Accept a portal request |
| POST | `/api/fhir/Claim/$submit` | 200 | △ | ○ | × | × | Accept a FHIR request and return an intake ClaimResponse |
| POST | `/api/intakes/fax` | 202 | △ | ○ | × | × | Accept a fax PDF |
| GET | `/api/cases` | 200 | △ | ○ | ○ | ○ | Retrieve the review queue |
| GET | `/api/cases/assignees` | 200 | × | ○ | ○ | ○ | List eligible reviewers |
| POST | `/api/cases/{case_id}/assignment` | 200 | × | ○ | ○ | ○ | Change or clear the assignee |
| GET | `/api/cases/{case_id}` | 200 | △ | ○ | ○ | ○ | Get case details for the caller's role |
| POST | `/api/cases/{case_id}/analysis/retry` | 202 | × | ○ | ○ | ○ | Retry a failed job for the current version |
| POST | `/api/cases/{case_id}/analysis/reanalyze` | 202 | × | × | ○ | ○ | Request analysis of a new document version after a policy change |
| POST | `/api/cases/{case_id}/information-requests` | 200 | × | ○ | ○ | ○ | Intake may save drafts. Nurses and physicians may issue requests after confirmation |
| POST | `/api/cases/{case_id}/information-requests/{request_id}/responses` | 202 | △ | × | × | × | Respond to an issued request and queue analysis |
| PATCH | `/api/cases/{case_id}/intake-fields` | 200 | × | ○ | × | × | Correct intake data |
| GET | `/api/cases/{case_id}/identifiers` | 200 | × | × | × | ○ | View patient and provider identifiers |
| POST | `/api/cases/{case_id}/documents` | 202 | △ | ○ | ○ | ○ | Submit an additional document |
| GET | `/api/cases/{case_id}/documents/{document_id}` | 200 | × | × | ○ | ○ | View a masked PDF |
| GET | `/api/cases/{case_id}/documents/{document_id}/fax-fields/{field}` | 200 | × | △ | × | × | View only the value of a field requiring intake review as a PNG |
| GET | `/api/cases/{case_id}/documents/{document_id}/original` | 200 | × | × | × | ○ | Download the original |
| GET | `/api/cases/{case_id}/criteria` | 200 | × | × | ○ | ○ | Inspect the applicable policy, assessments and citations |
| GET | `/api/cases/{case_id}/policy/pdf?document_version=…&record_id=…` | 200 | × | × | ○ | ○ | View the policy PDF used for analysis. A changed document version returns 409. An unknown policy edition or mismatched edition ID returns 404 |
| GET | `/api/cases/{case_id}/tools/{tool}` | 200 | × | × | ○ | ○ | Call a lookup tool |
| POST | `/api/cases/{case_id}/copilot` | 200 | × | × | ○ | ○ | Ask about a case or expedited deadlines |
| GET | `/api/cases/{case_id}/copilot` | 200 | × | × | ○ | ○ | View your own question intent history |
| POST | `/api/cases/{case_id}/decisions` | 200 | × | × | Conditional | ○ | Nurses may only approve eligible cases |
| GET | `/api/cases/{case_id}/feedback` | 200 | × | × | × | ○ | Get a candidate for a final signature and available synthetic examples |
| POST | `/api/cases/{case_id}/feedback/{decision_id}` | 200 | × | × | × | ○ | Record selection, dismissal or acceptance after expert review |
| GET | `/api/cases/{case_id}/audit` | 200 | × | × | ○ | ○ | Retrieve audit events for the case |

## Intake and duplicate handling

### Optional case assignment

Migrate the database to `0011_case_assignment`. Intake may assign a nurse or physician. Nurses can assign themselves or a physician. Physicians can assign themselves. Intake or the current assignee may clear the assignment. Assignments do not change viewing or decision rights.

Send both the new and expected values, for example `{"assigned_to":"nurse","expected_assigned_to":null}`. Use `null` for unassigned. Conflicts and finalized cases return 409. Refresh and review the case. Filter the queue with `?assignment=mine` or `?assignment=unassigned`.

### Submission matching and intake review

Matching runs on receipt for portal and FHIR submissions and after asynchronous analysis for fax. Eligible cases are open, have the same provider, member ID, service code and service date, and have no information request or decision history. A mismatch in NPI, plan, policy or encounter ID excludes a candidate if both sides supply the field.

- A single candidate merges automatically when the ten-digit NPI and nonempty diagnosis code sets match. For two structured requests without NPIs, matching uses the same provider account. Identical PDFs and matching diagnosis code sets also support matching. Multiple candidates, different quantities or different cost estimates prevent automatic merging. JSON `requested_units` and FHIR `item.quantity.value` must be positive integers.
- Intake staff compare earlier cases in `duplicate_candidates` on the new case and send `{"candidate_id":"earlier-case-UUID","decision":"merge"}` or use `"separate"` as the decision at `POST /api/cases/{case_id}/duplicate`. Unauthorized access returns 403. A candidate that no longer qualifies returns 409. The system records separation decisions and merge history.
- A merge preserves the first receipt. Escalation shortens the deadline to at most 72 hours from escalation. Submission history and distinct documents carry over. The earlier URL resolves to the merged case. Unreadable OCR or missing key fields prevent automatic merging.

### Checking required documents before submission

The provider **Request form** sends `{"plan_id":"DEMO-HEALTH","service_code":"SYN-SVC-001"}` to `POST /api/document-requirements`. Both fields are mandatory, with up to 64 characters each. Extra fields such as member IDs or attachments return 422. The lookup requires intake permissions and generates an audit record. It does not invoke AI, create a case, start a deadline or issue a formal document request.

The lookup selects the latest published edition effective on the current UTC date before matching the service code. It never consults evaluation fixtures, even with no published editions. Formal review uses the initial receipt time, so resubmissions or edition updates may yield different results.

| Response `status` | Interpretation |
|---|---|
| `matched` | One match. Returns policy ID, edition, title and document names deduplicated across criteria. |
| `incomplete` | One match with missing document requirements for some criteria. Show known requirements and prompt for confirmation. |
| `unmatched` / `ambiguous` | No match or multiple matches. Leave requirements undetermined. An empty list does not establish that no documents are needed. |

The browser checks PDF selections for each document before submission. **Submit anyway** remains available if files are missing, requirements are uncertain or lookup fails. Selections do not count as evidence. A PDF selected multiple times uploads once. The worker analyzes submitted PDFs after intake to verify evidence.

### FHIR submissions

This synthetic demo partially implements [FHIR R4 Claim](https://hl7.org/fhir/R4/claim.html) and [Da Vinci PAS](https://hl7.org/fhir/us/davinci-pas/) for submission and receipt only. Real EHR authentication, full profile validation and sending review results via FHIR are outside its scope.

In **New Authorization Request** (provider) or **New intake** (intake), choose **Import FHIR Bundle (test)**. Select the [synthetic request](../../backend/tests/fhir-request.json), then **Submit request** → **View case**. Verify `FHIR-MRI-1044`, an expedited 72-hour deadline and service `SYN-SVC-001`. Providers normally use **Request form**.

Run the API example from the repository root against the local synthetic demo.

```python
from pathlib import Path
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as api:
    api.post("/api/session", json={"account": "provider"}).raise_for_status()
    result = api.post("/api/fhir/Claim/$submit", headers={"Content-Type": "application/fhir+json"},
                      content=Path("backend/tests/fhir-request.json").read_bytes()).raise_for_status()
    assert result.json()["entry"][0]["resource"]["outcome"] == "queued"
    print(result.headers["Location"])
```

| Input | Intake rules |
|---|---|
| Bundle | A `collection` with up to 100 entries. Resolve references within the bundle using a unique fullUrl or ResourceType/id. Bundle.identifier system and value form the submission key. |
| Claim | One active preauthorization. identifier.value is the provider reference number. Cross-channel matching uses request content. Set processpriority to normal or stat. Deadlines start at first receipt by the server. |
| Patient / Organization | Supply one identifier each for the patient and sender. Use the example provider namespace, a US NPI or a synthetic dataset NPI for the sender. Providers must match their account ID. Try NPI examples as intake. |
| Coverage | One active primary coverage. The beneficiary and payor must match the Claim patient and insurer. The plan class supplies the plan ID. |
| item / diagnosis | One service with optional servicedDate. Supply a diagnosis code or reference a Condition for the same patient. Use one coding per code. |
| supportingInfo | Use valueAttachment or a DocumentReference for the same patient. Embed each PDF in data as base64. Limit submissions to four files of up to 40 MiB each. URL-only attachments, including dataset-relative paths, return 422. The server never fetches files or URLs. |

On success, ClaimResponse.id in the first response Bundle entry and Location identify the case. The queued status acknowledges receipt only. Check the case at Location for current review status, including after resubmission. Insufficient permissions return 403, changed submission key content or case mismatch returns 409, and unsupported formats or inconsistent references return 422. Errors use the existing API detail format. Sending FHIR to the portal endpoint also returns 422.

To verify, run `bru run --env local --bail` in `backend/tests/bruno-fhir` and `node tests/fhir.mjs` in `frontend`.

### Portal submissions

The following `POST /api/intakes/json` body tests intake without attachments. To check citations, use the initial demo with attachments.

```json
{
  "external_id": "DEMO-REQUEST-001",
  "submission_id": "DEMO-SUBMISSION-001",
  "member_id": "SYN-MEMBER-001",
  "provider_id": "provider-demo",
  "plan_id": "DEMO-HEALTH",
  "service_code": "SYN-SVC-001",
  "diagnosis_codes": ["M54.50"],
  "urgency": "expedited"
}
```

- `external_id` is an optional provider reference number. Submission history retains it. A matching number alone cannot trigger a merge. Input `case_id` serves as an alias when `external_id` is absent. Use the internal UUID from the response in subsequent URLs.
- `submission_id` is a per-submission deduplication key. The default is a content hash. Repeating identical content preserves the original receipt time. Reusing the key with changed content returns 409.
- `urgency` is `standard` (default, 168 hours) or `expedited` (72 hours). Deadlines run from first receipt.
- `diagnosis_codes` accepts up to 30 entries. `documents` accepts up to four objects with `filename` and a Base64-encoded PDF in `content_base64`. The decoded limit is 40 MiB per file.
- `estimated_cost` is an integer from 0 to 10,000,000 used to determine whether a second review is required. See [request definitions](../../backend/app/schemas/__init__.py) for other constraints.
- Case detail returns the submitted USD estimate to the provider and the higher of the submitted and configured amounts to staff. Unknown estimates are null. For open cases requiring two signatures, staff also receive `second_review.threshold` in USD and `second_review.reason` (`high_cost` or `first_signature`).

### Fax submissions

`POST /api/intakes/fax` accepts `multipart/form-data` with one mandatory PDF in `file`. Optional fields are `external_id`, `provider_id` and `urgency`. Resubmitting the same PDF for the same provider returns the original case even if the reference number changes. A different priority returns 409.

```python
# As above, api is an httpx.Client signed in as provider.
with open(".artifacts/demo/fax.pdf", "rb") as pdf:
    response = api.post(
        "/api/intakes/fax",
        files={"file": ("fax.pdf", pdf, "application/pdf")},
        data={"external_id": "POLICYLENS-DEMO-MRI", "urgency": "expedited"},
    )
    print(response.raise_for_status().json()["id"])
```

### Sample intake response (excerpt)

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "external_id": "DEMO-REQUEST-001",
  "status": "needs_review",
  "urgency": "expedited",
  "received_at": "2026-12-12T09:00:00Z",
  "due_at": "2026-12-15T09:00:00Z",
  "document_version": 1
}
```

## Reviewing cases and updating documents

`GET /api/cases` returns `{"cases":[...]}` with up to 100 entries. Open cases come first, followed in sort priority by deadline, receipt time and ID. Use `?page=1&page_size=10` for pagination, ordered by case number by default. On `needs_review` rows, clinicians receive `review_panel` (`overview` or `evidence`). The `actionable=true` filter excludes requests already signed by the current physician. For staff, the `unverified` urgency filter matches the corresponding Copilot group.

`GET /api/cases/{case_id}` returns the following information.

| Audience | Main fields |
|---|---|
| All roles with case access | Intake summary and `information_requests` history. Providers see only issued requests for their own cases. Their `missing_fields` and `information_request_fields` are empty |
| Intake, nurses and physicians | Internal `intake_review_fields`, role-specific extracted `fields` and `documents` with IDs, display names and versions |
| Nurses and physicians | `policy_id`, `policy_version`, `applied_policy`, `criteria`, `ai_recommendation`, `final_decision`, `approval_reason_optional`, `second_review_pending`, `first_outcome` and `already_signed` when awaiting a second signature, and up to 20 key `history` entries |

Use `document_version` and `applied_policy.record_id` from case details to fetch the policy PDF. If the edition used in analysis cannot be verified, `applied_policy` is null. Each criterion's `policy_page` and `supporting_policy_pages` refer to the policy PDF. See `citation.page` for the clinical document page.

- **Review and requests.** Suggest `attachments` only if attachments are missing and no documents have been submitted. Review unreadable submissions, unverified intake fields and applicable policies internally. Both suggestion lists clear after finalization or withdrawal. Viewing drafts sends no notifications.
- **Corrections.** Intake can send `{"plan_id":"DEMO-HEALTH"}` to `PATCH /api/cases/{case_id}/intake-fields`. A changed plan (1–64 characters after trimming) clears the previous policy ID, queues analysis with the new plan and records the field name and document version in the audit log. Other editable fields are `member_id`, `provider_npi`, `service_code`, `service_date`, `urgency` and `diagnosis_codes`. The response includes updated case details. Expedited requests cannot revert to standard.
- **Additional documents.** Send one PDF as `file` in `multipart/form-data` to `POST /api/cases/{case_id}/documents`. The response `id` identifies the document. Identical content returns the existing document ID and version.
- **Reanalysis.** Intake changes or new documents increment the case `document_version` and queue another analysis. Earlier results do not apply to the current version. Retrieve the latest version from case details before submitting a decision.
- **Intake fax verification.** Off by default. With `POLICYLENS_DEMO_ACCOUNTS=1` and `POLICYLENS_DEMO_FAX_PREVIEW=1` in a synthetic demo, intake staff see `documents[].fax_preview=true` for faxes on open cases. Supported fields are `service_code`, `diagnosis_codes` (single) and `urgency`. The server returns only an image of the value after verifying the current extraction source and OCR label, value, location and confidence. Page previews have been retired. Unauthorized access or unsupported fields return 403, unrelated cases or attachments 404, version changes during processing 409, unsafe previews 422 and unavailable conversion 503. The audit event is `intake_fax_field`. Disable this feature wherever real data is present.
- **Viewing documents.** Standard retrieval returns an `application/pdf` rebuilt from masked extracted text. Layout and visible content differ from the original. The physician-only `/original` suffix returns the original as `application/octet-stream`. `/identifiers` returns `member_id` and `provider_id`.

When the applicable policy needs review, case details for intake, nurses and physicians include `policy_diagnostic` with the plan, service code, UTC receipt date, cause (code, message) and action (next_step). Rechecking the current published catalog leaves saved review results intact.

### Retrying AI analysis

Case details for intake, nurses and physicians include `analysis_status` (queued / running / failed / completed) and `can_retry_analysis`. **Retry AI analysis** appears for a failed current job on a needs_review case without saved results. POST the current version, for example `{"document_version": 1}`, to reset attempts on that job. The response is 202 with `{"analysis_status":"queued","document_version":1}`. Check case details for completion. Document version, deadlines and fax access remain unchanged. Version mismatch, duplicate requests or ineligible states return 409. The analysis / requeued event records the actor and version.

### Reanalysis after a policy change

Nurses and physicians see `policy_change` if the edition used for analysis differs from the published edition applicable on the receipt date. Without a unique match, `current` is null and reanalysis is unavailable. The warning leaves finalization rules unchanged.

If eligible, send `document_version` and `policy_record_id` (`policy_change.current.record_id`). Changes to the case version, candidate or eligibility return 409. Once accepted, the worker reassesses the case against the published catalog available at execution time.

## Information requests and responses

Nurses and physicians send `document_version`, `revision` (0 for new drafts) and `suggestion_ids` (1–24 including a clinical suggestion) to `POST /api/cases/{case_id}/information-requests/compose`. It returns an English `message` and `source` (ai or template) without saving. Use IDs from case details. Internal checks are ineligible. Changes to suggestions or versions before or after generation return 409. Messages exceeding 2,000 characters return 422. If generation is unavailable or wording lacks supporting evidence, the API returns a validated template. Formal issuance requires separate clinical approval.

Suggestion `source` values are administrative, policy (published requirement) and analysis (requirement lacking a verified AI citation). Templates exclude internal checks. In the demo, a missing Plan ID permits clinical suggestions only when the analyzed demo plan matches the published edition. A warning prompts plan verification.

Case details group `information_request_suggestions` into administrative, clinical and internal items. Exclude internal checks from the message. Intake sees only administrative suggestions, with `clinical_draft_pending` indicating whether a clinical draft exists.

Apply migration `0007_clinical_drafts`. This workflow sends nothing externally and supports only cases with a demo account for the assigned provider. `GET /api/cases?inbox=true` bypasses the usual 100-case limit and sorts by response deadline, earliest first. Nurses and physicians see unissued drafts for the current version. Providers see unanswered requests addressed to them.

1. Intake sends `{"action":"save","document_version":1,"revision":0,"message":"Please attach the signed note.","due_at":"2030-01-02T10:00:00Z","requires_pdf":true}` to `POST /api/cases/{case_id}/information-requests`. Adjust the version and date for the case. Include a time zone and choose a future time no later than the decision deadline. Messages must contain 1–2,000 characters. Use the saved `revision` for updates.
2. A nurse or physician reviews a new (`revision=0`) or saved draft, edits it as needed and sends `action=send`, `confirmed=true` and the latest version and revision to the same URL. Missing confirmation returns 422. Issuance sets `pended_info`. Ordinary uploads, corrections and decisions remain blocked until the provider responds. Late responses remain valid and overdue requests never trigger automatic denial.
3. The assigned provider sends `multipart/form-data` to `POST /api/cases/{case_id}/information-requests/{request_id}/responses` with `message` (up to 2,000 characters) and `file` (up to one new PDF). A text-only response fails if a PDF is mandatory. Otherwise either field suffices.
4. Acceptance preserves case ID, receipt time and decision deadline, increments the document version by one and queues analysis. People review the text and the PDF enters the existing evidence analysis workflow. Intake cannot see the response text. Nurses and physicians review the response, latest documents and assessments.

Unauthorized issuance returns 403. Cases belonging to another provider return 404. Stale versions, duplicate responses, repeated PDFs or missing provider connections return 409. Invalid deadlines or mandatory fields return 422. Audit records include the action, outcome, IDs and version and exclude message text. See the [Bruno instructions](../../backend/tests/bruno-requests/README.md).

## RAG assessments and Copilot

### Where retrieval runs

```mermaid
sequenceDiagram
    participant U as Intake and review UI
    participant A as FastAPI
    participant D as PostgreSQL
    participant W as Worker
    participant M as Ollama
    U->>A: POST /api/intakes/json or /fax
    A->>D: Save request, documents and analysis job
    A-->>U: 202 with case ID and deadline
    W->>D: Retrieve job and documents
    W->>W: Extract PDF text, apply OCR if needed and mask
    W->>M: Generate retrieval embeddings
    W->>D: Rank with full-text and vector search
    W->>M: Assess criteria and select evidence
    W->>D: Validate citations and save results by document version
    U->>A: GET /api/cases/{case_id}/criteria
    A->>D: Read current results
    A-->>U: Policy, assessments and citations
```

This example assumes the case has documents and an applicable policy. Administrator search tests target a single policy edition. Copilot questions use saved analysis results.

### Reading criterion assessments

Sample `GET /api/cases/{case_id}/criteria` response showing one criterion.

```json
{
  "policy": {"id":"SYN-001","version":"1","plan_id":"DEMO-HEALTH","title":"Lumbar MRI"},
  "criteria": [{
    "criterion_id": "SYN-001-C1",
    "description": "The clinician's note expressly requests Lumbar MRI.",
    "status": "met",
    "required_documents": ["clinician request note"],
    "citation": {
      "document_id": "00000000-0000-4000-8000-000000000002",
      "page": 1,
      "text": "Requested service: Lumbar MRI."
    }
  }]
}
```

- `met` indicates satisfaction, `not_met` indicates failure and `unclear` defers judgment. Contradictory evidence can produce a citation even for `unclear`. If no citation is possible, expect `citation: null`.
- `policy` identifies the applicable insurance policy. `citation.document_id` identifies the supporting submission. Page numbers start at one.
- `{"criteria":[],"policy":null}` means no current assessment is available. Processing may be pending, analysis may have failed or no policy may apply. Check case details and `analysis` events in `/audit`.

### Questions, history and lookup tools

Send a 1–1,000 character question to `POST /api/cases/{case_id}/copilot` or its `/stream` variant. Include the optional positive integer `document_version` from the open case, e.g. `{"question":"What evidence is missing?","document_version":2}`. A version mismatch returns 409. If the analysis changes during streaming, discard the turn on an error event with status 409 and refresh the case. `agent` answers include verified citations when available. `fallback` returns a retry message without citations.

The model selects up to three read tools. The server controls case access. For a review question, Copilot returns the recorded findings and citations. For other evidence questions, it first checks accepted quotes and masked retrieval candidates from that analysis. If these are insufficient, it searches the available masked patient pages and the exact policy edition used for review, including a retired edition. The model selects references and the server verifies the excerpts. Audit records omit full questions and answers.

| Sample question | Source and behavior |
|---|---|
| What is this case about? / When is this case due? | Current case summary and UTC deadline. History records `case_info`. Database lookup only, with an empty citation array |
| What documents are missing for the lumbar MRI? | Current unmet or unclear criteria, required documents and available citations |
| Which expedited cases are at risk of missing their deadlines? | Up to 25 open expedited cases across the queue that are overdue or due within 24 hours, sorted by deadline |
| Why? | Uses the last criterion or deadline question for the same user, case and document version |

`GET /api/cases/{case_id}/copilot` extracts question intents from your 20 latest events. Each entry in `turns` contains `intent`, `at` and `document_version`. Full questions and answers are omitted.

`GET /api/cases/{case_id}/tools/{tool}` returns `{"tool":"policy","result":{...}}`. Choose one of five tools.

| tool | Returned information |
|---|---|
| `case_info` | Case ID, status, urgency, receipt time, deadline, requested service and code, diagnosis codes, plan, submission channel, PDF count, document version and current analysis policy. Member and provider IDs are masked. A missing service name is filled only for a unique published catalog match |
| `policy` | Applicable policy ID, edition, plan and name |
| `history` | Case status and submission channels and receipt times for up to 25 recent submissions |
| `code` | Service code and published policy match |
| `eligibility` | Simulated eligibility with no live insurer lookup |

## Final decisions and audit

Signatures accept an optional `feedback_code` with values `missing_evidence`, `policy_interpretation`, `criterion_assessment`, `additional_documentation`, `clinical_judgment` or `other`. Existing reason and signature requirements still apply.

Physicians with viewing and decision permissions retrieve candidates via `GET /api/cases/{case_id}/feedback`. With no candidate, `candidate` is null. POST the latest `document_version` and `status` to the candidate's `decision_id` endpoint. Move from `pending` to `selected` or `dismissed`, then from `selected` to `accepted` or `dismissed`. Only on acceptance, pass the reviewed synthetic example's `case_id` and `digest` as `synthetic_id` and `fixture_digest`. Version or state conflicts return 409. Refresh and review again. Acceptance and dismissal are terminal and preserve the original physician decision.

The administrator endpoint `GET /api/operations/quality` returns `feedback` with finalized counts (total), recommendation and decision pairs (matrix), counts by reason (reasons) and candidate status counts (candidates). These are independent of the selected evaluation run.

**Submitting a decision changes case state.** Use a synthetic practice case for tests. AI recommendations and final reviewer outcomes occupy separate fields.

Sample `POST /api/cases/{case_id}/decisions` input. Always replace the version with the target case's latest value.

```json
{
  "outcome": "partial",
  "reason": "Synthetic review completed for the documented service only.",
  "document_version": 2
}
```

- `outcome` accepts `approved`, `denied` or `partial`. A reason is optional only when AI recommends approval and the reviewer approves. Supplied reasons must be 8–3,000 characters long.
- Nurses can submit only `approved`. In case details, `nurse_approval_blocker` is `null` if eligible and otherwise explains the restriction. The API checks [signature conditions](../adr/0009-nurse-approval.md) again on submission.
- If the higher of the estimate and configured service cost meets or exceeds `POLICYLENS_HIGH_COST_THRESHOLD` (default 10,000), a different physician must sign the same outcome for the same version.
- The response contains case details. Even with a 200 first signature, `second_review_pending: true` means the decision is pending. Check `final_decision` after finalization.
- `GET /api/cases/{case_id}/audit` returns up to 100 `events`, newest first. Check `event`, `at`, `account`, `role` and `outcome`. Consult `final_decision` to distinguish a rejected operation from a clinical denial.

## Troubleshooting

A typical error body is `{"detail":"stale_document_version"}`. All input validation failures use `invalid_request`. Compare field names, types and constraints with Swagger UI.

| HTTP | Common detail | What to check |
|---|---|---|
| 401 | `session_required`, `account_unavailable` | Check login status, account revocation and demo authentication |
| 403 | `permission_required`, `intake_role_required`, `provider_scope_required` | Check role and provider ID |
| 403 | `nurse_approval_blocked` | Refresh the case and review the nurse's `nurse_approval_blocker` and latest documents |
| 403 | `cross_origin_request` | Check the write request's Origin and `POLICYLENS_ALLOWED_ORIGINS`. Use the Python example above if Swagger UI writes fail |
| 404 | `case_not_found`, `document_not_found` | Verify ID type and case association. Other providers' cases also return 404 |
| 409 | `submission_key_reused`, `case_already_decided` | Check for changed content under the same submission key or updates to a finalized case |
| 409 | `masked_document_unavailable` | Check current analysis results and extracted pages for the document |
| 409 | `stale_document_version` | Review the latest documents and assessments before deciding |
| 409 | `distinct_second_reviewer_required`, `second_review_outcome_conflict` | Verify that a different physician signed and the outcomes match |
| 422 | `invalid_request`, `invalid_or_oversized_pdf`, `decision_reason_required` | Check input format, PDF size and decision reason |
| 503 | `database_unavailable` | Check database connectivity and migrations |

## Implementation and test references

[Routes](../../backend/app/main.py) · [Authentication and permissions](../../backend/app/services/auth.py) · [Response generation](../../backend/app/presenters/__init__.py) · [Intake](../../backend/app/workflows/case_intake.py) · [Final decisions](../../backend/app/workflows/case_decision.py) · [Lookup tools](../../backend/app/agents/copilot/tools.py) · [API tests](../../backend/tests/api/test_api.py) · [UI tests with a live model](../../frontend/tests/live-review.mjs)
