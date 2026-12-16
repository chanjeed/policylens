# Review workflow and adoption

[PolicyLens adoption decision](#policylens-adoption-decision) · [PolicyLens business design](#policylens-business-design) · [Measuring review outcomes and costs](#measuring-review-outcomes-and-costs)

## PolicyLens adoption decision

**Production rollout remains on hold.** Continue local testing with synthetic cases under the [readiness decision](../readiness.md). The next decision is whether stakeholders can agree on a comparison that tests for shorter reviews and fewer missed deadlines while preserving source verification by reviewers and final decisions by people.

After the change, the [200-case synthetic evaluation](../../backend/evals/final-20261215.md) recorded zero incorrect approvals and 14 unnecessary holds. The effort required to review those holds affects the value of adoption. In the [business and cost scenarios](#measuring-review-outcomes-and-costs), 40% adoption, one minute saved per case and 25% realization yield a monthly net loss of about USD 21,000. Payback remains uncertain pending actual unit costs and field observations. All designs, timelines and assignments are proposals.

### P1 · Rollout criteria and responsibilities

| Stage | Proposed evidence required to advance | Proposed decision participants |
|---|---|---|
| Prototype | M16 assessment materials, dependency reassessment for the current candidate and hosted CI results | Platform and Security |
| Staging | Records of access control, load, restore and rollback exercises under production-like conditions | Operations and Privacy |
| Shadow | Legal and clinical approval before using real data, plus a comparison that does not influence existing decisions | Clinical lead |
| Limited pilot | Work time by reviewer, extra effort from unnecessary holds, missed deadline rate and actual unit cost | Operations lead and Finance |
| Phased rollout | Safety, service level objectives (SLOs) and stop criteria checked for each cohort | Operations and clinical lead |
| Full operation | Documented approval of residual risk, budget and support arrangements | Business sponsor and approving departments |

The [90 historical dependency rows](../readiness.md) do not establish the current vulnerability count. For each candidate, link the commit, image IDs, effective configuration, latest scan results, disposition of each row and approved exceptions to the [release evidence](../engineering/release-evidence.md). Record CI decisions on functionality, dependencies, secrets and clinical safety. Verify the previous version and database compatibility before rollout. If a problem occurs, pause expansion and revert to a version with confirmed compatibility. Check versions, intake, signatures and backlog counts across all targets. If versions are incompatible, consult the [proposed recovery procedures](production-plan.md) before deciding how to proceed.

#### Proposed roles by decision

| Decision | Responsible (R) | Accountable (A) | Consulted (C) | Informed (I) |
|---|---|---|---|---|
| Model changes and clinical risk | AI evaluation team | Clinical lead | Reviewers, Privacy and Finance | Operations |
| Policy publication | Publisher | Policy owner | Clinical approver | Reviewers |
| Production data use | Data steward | Privacy lead | Legal and clinical team | Business sponsor |
| Release | Platform | Business sponsor | Clinical team, Operations, Security and Finance | User departments |
| Suspending AI during an incident | Technical team | Incident commander | Clinical team and Privacy | User departments and business sponsor |

Names, deputies, contact details and approval authority remain open. Obtain each department's required approvals separately.

### P2 · Assumption register and follow-up

| Unverified assumption | Source and evidence | Decision affected |
|---|---|---|
| The assignment's 20,000 cases per day and threefold Monday peak match actual operations | Intake distribution by weekday and hour from Operations | Capacity and cost |
| Assistance saves three minutes on average | Reviewer comparison and correction time | ROI and workflow scope |
| External models are permitted | Contract review by Legal and Privacy | Hosting and transmission boundaries |
| The scope of nurse approvals can be defined | Clinical lead's review of procedures and credentials | Permissions and second review |
| Deadlines can be adjusted while awaiting documents | Operations lead's deadline rules | Missed deadline calculation |

After observing staff, agree on priorities and measures, run a small comparison, refine the workflow and measure again. Add the verification date, supporting evidence, decision, approver and conditions for reconsideration to each entry.

| Proposed timing | Outcomes to confirm with the customer |
|---|---|
| Days 1–30 | Agree on current practice and targets through observation and assign owners to open questions |
| Days 31–60 | Review comparative results, cost sensitivity and gaps in load tests and incident drills |
| Days 61–90 | Decide whether to pilot and define training and stop procedures. Repeat validation if criteria are unmet |
| After pilot launch | Clinical staff and Operations review incorrect recommendations and backlogs weekly. Business and Finance review adoption and net benefit monthly. Record decisions to continue, scale down or reassess |

## PolicyLens business design

### 1. Scope and product behavior

PolicyLens helps US health insurers receive prior authorization (PA) requests and decide them against medical policies within the applicable deadlines. In the current workflow described in the assignment, nurses and physicians search attachments for evidence and ask providers for missing information. [Assignment, p. 1](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=1)

On receipt, the system runs OCR, extracts information, checks for missing documents and matches evidence to policy criteria. Staff select a case from the queue, review the evidence in case details and record the next action. They can ask follow-up questions about evidence or missing documents in the case chat. **AI recommends approval or referral for clinical review. An authorized person records the final decision.** See the [architecture design](architecture.md) for intake, processing and decisions.

#### Queue and navigation

The queue shows the time of the last successful list fetch under “Last updated,” down to the second and explicitly in UTC, like decision deadlines. Copilot questions still include the device time zone. Among open cases, “Overdue” counts cases at or past their deadline. “Due within 24h” counts future deadlines up to and including 24 hours away.

At widths of 1,100 px or less, the queue switches to cards with search and sorting controls. The “Filters” count covers active urgency, status and assignee filters. Users can remove filters individually even when the panel is closed. Case detail panel buttons wrap at widths of 900 px or less.

Changing the assignee filter preserves the status filter. Previous and next navigation in case details uses the queue filters and order captured when the user opened the case. Each destination loads fresh case data. Return to the queue for the latest ordering. Moving between cases during decision entry requires confirmation to discard changes. Retrying a failed queue or case load never resubmits a decision.

“Help” in both page headers explains search, panel navigation and deadlines. Users with access to review documents also see how to verify evidence. Esc closes help and returns focus to its trigger. “Queue help” explains the metrics and lets users disable the search shortcut. With intake closed and focus outside an input, press `/` to focus search. Esc in the search field clears only the search term. On the case panel buttons, use the arrow keys to move left or right, Home or End to reach the first or last button, and Enter or Space to open a panel.

#### Case review and safeguards

“Next action” directs users according to their permissions and the case state. For reviewers, “Human review” shows whether a final decision is missing, a second review is pending or a result is final. “AI recommendation” links to all criteria or flagged criteria. Selecting a citation opens the corresponding source page. Instructions for checking evidence appear below the recommendation.

“Review criteria” preserves the current filter. “Review flagged criteria” shows only unmet and unknown criteria, and “Review all criteria” shows the full list. Expand “Flagged items” to inspect issues in the recommendation. “Go to decision” moves focus to the decision heading without submitting. Before submission, nurses and physicians check the case ID, service, document version, decision and entered rationale. They can return to edit.

When the policy version used for analysis differs from the version applicable on the receipt date, nurses and physicians see a warning in case details. They can continue reviewing under the original criteria. For eligible unsigned cases with one applicable candidate, “Re-analyze case” optionally starts another analysis. This increments the document version and preserves the receipt date, deadline, attachments and previous results. Draft requests for additional information do not carry over.

When users cannot set a response deadline for additional information, the reason appears in red if the decision deadline has passed. It appears in yellow if the deadline is missing, invalid or earlier than the next selectable time.

During intake or decision entry, following a link to another screen, selecting a case row, switching accounts or signing out prompts users to confirm discarding changes. During intake, closing a populated form, switching to the inbox or changing entry methods also prompts for confirmation. Reloading or closing a tab uses the browser's standard prompt. History navigation prompts only when the browser supports canceling the transition. Input stays on the current page and cannot be restored after leaving.

If a network or server error prevents a case refresh, the page retains the decision input and blocks confirmation. After recovery, a changed document version requires a fresh evidence review. A temporary session verification failure hides the screen pending another check. Access denial or an account change clears the previous input.

### 2. Proposed workflow after adoption

| Stage | Primary participants | Work and handoff |
| --- | --- | --- |
| 1. Submission and intake | Provider, system | Normalize fax, scanned PDF, portal and FHIR submissions into a common case format. Link resubmissions to the existing case. Track deadlines from first receipt, allowing 72 hours for expedited requests and seven calendar days for standard requests. |
| 2. Intake verification | Intake specialist | Check low-confidence fields such as member, requested service and code, diagnosis code and urgency. Review possible duplicates. Consult only the documents needed for intake. |
| 3. Document collection | Intake specialist, provider | Check missing items, use a draft request to seek additional documents and record the request. Attach later submissions to the same case and recheck completeness. |
| 4. Policy matching and initial review | System, nurse reviewer | Show the applicable policy version, each criterion's status (met, unmet or unknown) and supporting pages. The nurse verifies evidence and decides whether to request documents or refer to a physician. AI recommends approval when evidence supports every criterion. |
| 5. Final decision and notification | Authorized reviewer | Verify role and prior involvement before finalizing. Physicians decide denials and partial approvals. High-cost cases require second review. Record reasons for overrides and notify the provider of specific policy grounds for denials. |

The queue shows the current owner, reason for delay and next action alongside time remaining. Examples follow.

| Situation | Queue information and response |
| --- | --- |
| Awaiting documents | Show missing items and request status. Resume review on the existing case when documents arrive. |
| Unclear policy or evidence | Identify criteria with missing or conflicting evidence for human follow-up. |
| Awaiting physician or second review | Show the referral reason, next reviewer and deadline. |
| OCR or AI outage | Show pending processing, continue intake and deadline tracking, and route cases to manual review as needed. |

[Assignment, p. 1, core requirements](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=1) · [p. 3, approval workflow and recovery](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3)

### 3. User roles and explicit permissions

The core requirements identify three payer roles. The table records only what the assignment states. **Yes means explicitly permitted, No means prohibited or reserved for physicians, and a dash means unspecified for that role.**

| Action | Intake specialist | Nurse reviewer | Physician reviewer |
| --- | :---: | :---: | :---: |
| View clinical documents needed for intake | Yes | — | — |
| View clinical documents beyond intake needs | No | — | — |
| Review clinical documents against medical policy | — | Yes | Yes |
| Finalize an approval | — | — | — |
| Finalize a denial | No | No | Yes |
| Finalize a partial approval | No | No | Yes |
| Edit and sign a draft denial rationale | — | — | Yes |

**Providers** are external users who submit requests and additional documents. The advanced portal requirement limits them to their own cases. Facility representation and delegation need clarification. **Second reviewers** are required for high-cost cases. Their qualifications and independence need confirmation. Final signature by the person who edited the case during intake is restricted. Approval authority remains open because the assignment requires role validation for every final decision without specifying which roles may approve. [Assignment, p. 1](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=1) · [p. 2, access and portal](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=2) · [p. 3, approval workflow](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3)

**Prototype permissions.** Under [ADR 9](../adr/0009-nurse-approval.md), nurses may personally verify and approve standard-cost cases only when citations support every criterion in the current version, AI recommends approval and no outstanding questions remain. Intake editors cannot sign their own cases. Physicians handle overrides, denials, partial approvals and high-cost cases. Automated approval by System is a potential future extension. The prototype requires human signature.

#### 3.1 Separating clinical policy approval from publication (future proposal, unimplemented)

The same administrative permissions currently allow draft editing and publication. The proposed process below governs versions of review criteria separately from individual case approvals. Agree on approver qualifications and scope with the adopting organization.

1. The System Admin registers the source. AI drafts candidate criteria, OR conditions and supplementary page references.
2. The Medical Director checks the original to verify whether each alternative independently satisfies the condition and whether definitions, exceptions and required documents are complete. After corrections, the director approves that version or returns it with a reason.
3. The System Admin may publish only the exact approved version. The API rejects publication by the approver and republication of unapproved older versions. Changes to the source or criteria invalidate approval. The currently published version stays in force until reapproval.
4. Log the version, actor, timestamp and reason for every approval, return, publication and rejection.

### 4. User stories and acceptance criteria

P0 covers initial demo priorities. P1 covers advanced requirements. Proposed assignments and screen actions follow the explicit permissions above.

| ID and priority | User story | Acceptance criteria |
| --- | --- | --- |
| US-01 · P0 | **As an intake specialist**, I want to manage fax and portal requests in one queue and see what needs correction. | OCR processes image PDFs and highlights low-confidence fields. Resubmissions share one case and retain the first receipt time. |
| US-02 · P0 | **As an intake specialist**, I want to specify missing documents and resume review when they arrive. | The screen shows missing items and a draft request. Adding documents to the same case allows a new completeness check. |
| US-03 · P0 | **As a nurse reviewer**, I want to go directly to evidence for each criterion. | Each criterion shows a status, policy version and supporting pages. Insufficient evidence yields “Unknown.” |
| US-04 · P0 | **As a nurse reviewer**, I want to see which cases risk missing deadlines and why. | The queue distinguishes expedited and standard deadlines, sorts by time remaining and shows status, owner and next action. |
| US-05 · P0 | **As a physician reviewer**, I want to check referral reasons and evidence before recording a final decision. | Only authorized physicians can finalize denials or partial approvals. High-cost cases require second review. The audit trail records the decision maker, reason, policy version and citations. |
| US-06 · P1 | **As a provider**, I want to see what else my case needs without calling. | Providers see status and additional requests in plain language for cases they may access. |

### 5. Proposed screens

The workbench has two screens, the queue and case details. Users request documents, refer to physicians, record decisions and open chat from case details. System administrators have a separate [policy library](ai-design.md#managing-the-policy-library) for listing and registering shared policies, reviewing originals and extraction drafts, testing search, publishing and retiring versions. Administrative privileges exclude case viewing and review.

| Screen | Display and actions |
| --- | --- |
| **1. Queue** | Case ID, service, urgency, time remaining, status, reason for delay and next action. Sort by time remaining by default and filter by assignee, urgency and status. |
| **2. Case details** | Deadline, status and next action at the top. Tabs for Overview, Policy and Evidence, Documents and History. Selecting a criterion opens the corresponding source page. Actions and chat retain the case context. |

The same case detail screen adapts to each role. Intake emphasizes fields requiring correction and submitted documents. Reviewers see criteria alongside source material, with separate labels for the AI recommendation and the human decision. Authorized staff see signature controls. On confirmation the API rechecks assignment, role and prior involvement.

| Case action | What to verify |
| --- | --- |
| Request additional documents | An administrative intake draft is optional. Whether using a draft or composing directly, a nurse or physician checks and edits the text, response deadline and PDF requirement before issuing the request. The assigned provider responds from the inbox on the same case. The decision deadline stays in force while waiting. Review resumes on the latest version after acceptance. History shows both request and response. |
| Refer to physician | Referral reason, criteria and evidence requiring review, and decision deadline. |
| Final decision | Decision, policy version, evidence, rationale and any second review requirement. |
| Copilot | Answers to questions such as “Why is this unknown?” and “Which page supports this?” Users can open the supporting page from the answer. |

### 6. Initial demo and open questions

**Initial demo.** Cover fax OCR, portal JSON and FHIR R4 prior authorization requests with at least ten medical policies. Demonstrate two questions. “Does this lumbar MRI request meet the criteria, and what is missing?” “Which expedited cases risk missing their deadlines, and why are they delayed?” Use the two screens from intake through evidence review to a human decision. Existing cross-channel resubmissions cover portal and FHIR, so prepare a matching synthetic pair for a fax and portal duplicate demo. [Assignment, p. 5, implementation scope](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=5) · [Request fixtures](../../dataset/pa_requests/README.md)

**Customer confirmation.** Confirm which roles may approve which services, the high-cost threshold, second reviewer qualifications, deadline rules during document waits or urgency changes, and provider delegation and access. The requirement to verify human authority for every final decision follows the assignment's approval workflow. [Assignment, p. 3](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=3) · [p. 5, decision data](../../AI-Powered_Prior_Authorization_Copilot.pdf#page=5)

**Technology decisions.** The UI uses Next.js and TypeScript. Asynchronous processing uses FastAPI, a separate worker and PostgreSQL jobs. Tesseract is replaceable. Compare PostgreSQL and BM25 before choosing production search. See the [architecture design](architecture.md) for other candidates, lessons from prior evaluations and the validation plan.

## Measuring review outcomes and costs

**P0 · Proposed validation plan.** Test whether the [review workflow](#policylens-business-design) reduces hands-on review time and missed deadlines while reviewers continue to check source documents and make final decisions. No predeployment baseline is available. The current practices below are hypotheses to check in interviews. The proposed improvements are relative to the baseline.

| Assumed current practice | Workflow to test | Measure and proposed target |
|---|---|---|
| Staff transcribe faxes and check for resubmissions by hand | Staff verify OCR output and possible duplicates | Measure minutes spent transcribing and correcting records and count duplicate processing events before setting a target |
| Reviewers search for a policy and compare it with the source | Open the relevant page from a citation | Cut median time from starting a search to confirming evidence by 60% |
| Reviewers check for missing documents individually | Review potential gaps by criterion | Reduce the share of cases requiring repeated requests among all cases with a request for more documents by 20% |
| Staff check deadlines individually | Use a queue ordered by deadline to check urgent cases | Reduce the share of cases unfinished at their deadline among all cases due in the period by 50% |
| Staff read records and document their decisions | Reviewers check recommendations against source documents and sign | Reduce mean hands-on time per completed case by 40% and increase completions per full-time equivalent reviewer-day by 30% |

#### Proposed comparison protocol

1. The operations lead observes staff and standardizes when the clock pauses for additional documents, how to count reopened cases and how to measure work hours. Use only synthetic cases until data use is approved.
2. Prepare distinct cases of similar difficulty and alternate the order of assisted and unassisted review across reviewers. Report sample sizes and missing observations by channel, urgency and page count. Include corrections, rechecks and second reviews in work time. Report time waiting for external responses separately.
3. The clinical lead independently verifies the reference decisions. Proposed safety criteria are zero incorrect approval recommendations, zero automated denials and zero data disclosures. Pause expansion and assess impact if any occur. Include the extra effort from unnecessary holds when recalculating benefits.

In the [200-case synthetic evaluation](../../backend/evals/final-20261215.md), incorrect approvals fell from 3 to 0 after the change, unnecessary holds rose from 13 to 14 and approval recall fell from 63.9% to 61.1%. Time savings in actual operations and safety on unseen cases remain unverified.

#### Internal sensitivity analysis

The [presentation scenario](../../docs/customer/02-business/business.md) illustrates gross capacity at 5 million requests per year, $50 per hour and $515,923 in annual cloud and model costs. The internal model below uses a different volume and hourly cost, partial adoption, realization, integration and operating costs. Do not present the two scenarios as the same financial estimate.

All inputs are assumptions. Hold monthly volume at 440,000 cases (the assignment's 20,000 per day × an assumed 22 days), labor at USD 40 per hour, upfront cost at USD 500,000 and monthly cost at USD 50,000. The realization rate is the share of time saved that can reduce overtime or increase throughput. The labor value of time saved may exceed actual cash savings.

Monthly benefit = volume × adoption × net minutes saved per assisted case ÷ 60 × hourly labor cost × realization rate. First-year ROI = (12 × monthly net benefit − upfront cost) ÷ (upfront cost + 12 × monthly cost). Assume constant adoption from month one.

| Scenario | Minutes saved | Adoption | Realization rate | Monthly benefit (USD) | Monthly net benefit (USD) | First-year ROI | Payback in months |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conservative | 1 | 40% | 25% | 29,333 | −20,667 | −68.0% | No payback |
| Base | 3 | 70% | 50% | 308,000 | 258,000 | 236.0% | 1.94 |
| Optimistic | 4 | 80% | 60% | 563,200 | 513,200 | 514.4% | 0.97 |

Replace the upfront assumption with estimates for development, integration, migration and training. Estimate monthly costs for compute, databases, document storage and backups, OCR, AI, monitoring, maintenance and clinical evaluation. Compare in-house and external options over the same period and volume.

Calculate costs separately for analysis and Copilot. Multiply input and output token counts by their respective rates and include retries, retrieval and OCR. Include failed attempts in total variable cost, divide by successes and multiply by 1,000 to obtain cost per 1,000 successes. Report this metric as undefined if there are no successes. Finance and Operations should separate volume and unit cost effects in monthly budget variances and check retry rates and context length when unit costs rise.
