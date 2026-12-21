# PolicyLens | Speaker notes

Plan for 8 minutes 55 seconds of speaking and pauses, plus a separate 5-minute live demo after Slide 10. The timestamps include the demo. Aim for 100 words per minute and keep 65 seconds in reserve. Slides 13–44 are for questions only.

## 1. Introduction and prior authorization

0:00 – 0:35

Hello everyone. This is PolicyLens, an AI copilot for prior authorization.

Imagine a patient needs an MRI. Before the scan, their health plan may need to approve it.

Reviewers need to know which policy requirements the record supports. PolicyLens helps reviewers find the passages that support each one. AI finds the evidence. Clinicians decide.

## 2. 20,000 requests a day. Every minute matters.

0:35 – 1:15

Imagine a health plan with four million members.

It receives twenty thousand requests a day by fax, portal or FHIR.

A single request can span twenty to two hundred pages.

For eligible urgent requests, reviewers have just seventy-two hours. For eligible standard requests, they have seven calendar days.

Saving one minute per request could free up over three hundred staff-hours a day. Where does that time go?

## 3. Manual review creates four major bottlenecks

1:15 – 1:55

A clinic submits the same MRI request online and by fax.

Staff retype the fax details.

They compare both submissions before merging them.

The note confirms six weeks of treatment, but staff can’t find the required care summary. They contact the clinic and wait.

A nurse checks the evidence against the policy.

How could we simplify that work?

## 4. PolicyLens addresses all four bottlenecks

1:55 – 2:45

Here’s the same request with PolicyLens.

It extracts details from the fax. Staff check uncertain fields.

It flags a possible duplicate. Staff compare the two submissions and confirm the match before merging them. This keeps the decision to combine patient records with staff.

If the care summary is missing, PolicyLens drafts a request. Staff review it before sending.

For each policy criterion, the nurse can open the cited passage on a masked page. The physician makes the final decision.

## 5. How PolicyLens supports each review step

2:45 – 3:10

We choose tools by task.

OCR reads faxes. Rules compare member and service details to flag possible duplicates.

Generative AI drafts requests for missing records.

MedCPT finds and ranks clinical evidence.

How does that work in practice?

## 6. How PolicyLens processes requests in the prototype

3:10 – 4:00

Our prototype uses synthetic records.

PostgreSQL saves each case and queues a job so staff can keep accepting requests while a worker analyzes the documents.

The worker reads scans locally. We mask known identifiers before sending text to OpenAI.

If OpenAI times out, we can use a local model. A human reviewer always checks the results.

If masking fails or the model refuses for safety reasons, we stop processing that request.

## 7. How AI finds evidence and handles uncertainty

4:00 – 5:00

What happens when the evidence is unclear?

We combine keyword search with MedCPT, rerank passages, check policy criteria and verify citations.

Copilot uses one agent with thirteen read-only tools. Access depends on permissions.

We chose one agent to limit latency and cost, simplify access control and make tool calls easier to audit.

A nurse asks, “What’s missing for this MRI?” The agent selects Review criteria. The note confirms six weeks of treatment. The nurse checks for a separate care summary.

Copilot cannot approve or deny the request.

## 8. What must change before production deployment?

5:00 – 5:35

Today, the prototype runs on one machine.

Our production targets are twenty thousand daily requests, Copilot responses within eight seconds for ninety-five percent of questions, and ninety-nine point nine percent availability.

We still need load tests, recovery drills, privacy checks and independent clinical validation.

These targets remain untested. How would we scale?

## 9. Proposed Azure architecture for secure, scalable review

5:35 – 6:30

In our Azure proposal, portal and FHIR requests go through the gateway.

At the top, when a fax reaches Blob Storage, Event Grid sends a notification to Service Bus.

An intake worker checks for duplicates and calls the same API.

A separate queue lets AI workers scale independently as demand grows.

Workers mask known identifiers. The AI gateway allows only approved routes. If none are available, staff review the case manually.

How well did our prototype perform?

## 10. 93% recommendation agreement across 200 synthetic cases

6:30 – 7:35

In the December 17 evaluation, we tested two hundred synthetic cases across twenty policies.

Recommendations matched the reference in ninety-three percent of cases. Agreement reached ninety-six percent for criteria and ninety-nine point eight percent for citations with reference quotes.

We observed no unsupported approval recommendations in this sample.

But of the thirty-six cases labeled for approval, PolicyLens identified twenty-two and held fourteen for review.

In all fourteen, it marked the second criterion as unclear. We need clinicians to validate these results and investigate those holds.

Let’s see this live. Watch how a nurse checks the original evidence before requesting a missing document.

**Evaluation source (do not read aloud)**

Run 20517ea6-f653-473c-b4da-b51c9557544d · Case analysis P95 3.29 s, excluding queue time. This does not measure live Copilot latency.

## Live demo | 7:35–12:35

Show the provider form and the published MRI policy. Open PA-0001042 and check the analysis status and review heading. If analysis has finished, compare the cited findings with the clinical note. Ask Copilot about missing documentation and draft a request only if needed. For PA-0001043, check whether a first physician has signed. Demonstrate the first review if pending, then switch reviewers when the case requires a second signature. Return to Slide 11.

## 11. AI-assisted review could save 24 minutes per 110-page case

12:35 – 13:10

How much time could this save?

For a 110-page case, we estimate 33 minutes of manual review.

If a nurse checks 20 percent of the pages with AI, that falls to nine minutes.

That’s a potential 72 percent reduction.

But shorter cases save less time. So what does this mean for ROI?

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions.

## 12. Projected first-year ROI of 7.6% — validate before scaling

13:10 – 13:55

We assume 60 percent of cases have only 20 pages.

That brings the average saving down to about fourteen and a half minutes, with a projected first-year ROI of 7.6 percent.

One extra minute could nearly eliminate that return.

I recommend piloting with one team and validating time savings, quality and ROI before expanding.

AI finds the evidence. Clinicians decide. Thank you.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions.

## 13. What changes in the review workflow? (Q&A only)

We expect the biggest time saving to come from reading fewer pages.

Staff also check six fields instead of typing them. They still check three rules and make the final decision.

The ROI model keeps the earlier assumption of 14 unnecessary holds per 200 cases, at two minutes each. We need to measure actual rework with staff.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 14. What did the prototype actually measure? (Q&A only)

We timed the software. We did not time nurses.

We tested three file sizes. For each size, we ran five tests after a warm-up. Opening a link and switching tabs took about a fifth of a second.

The browser test used a known link. In a separate MedCPT evaluation, 559 of 560 citations matched the reference. We observed 14 unnecessary holds in 200 synthetic cases. The cost model assumes two minutes of rework for each hold.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 15. What does the production architecture cost? (Q&A only)

The cost depends in part on how many pages we process.

We pay for the API, database and queue all year. Long files also need more storage and more time for OCR.

We used public Azure prices for the East US region. We still need to test the design on a busy Monday. We may need more capacity.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 16. What does it take to launch and run the service? (Q&A only)

We budgeted about five hundred and seventy-nine thousand dollars to set up the system. That covers development, testing and training.

We also set aside about four hundred and forty-one thousand dollars a year for support staff. This includes security and clinical checks.

The budget uses the December 15 baseline. On December 17, the 200 MedCPT cases used 228,259 input and 21,975 output tokens. The number of calls per case in production is still an assumption.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 17. How does the rollout affect annual value? (Q&A only)

We plan to start with a small group and grow each quarter.

We use the share of manual requests as a first estimate of which cases could use AI. We expect to reach about four hundred and thirty-six thousand cases in year one.

We count half the value of the time saved. The plan may use that time to handle more cases. It may still pay the same salaries.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 18. ROI sensitivity (Q&A only)

The result depends on how many pages staff still need to check.

Look at the middle column. If staff read twenty percent of the pages, the estimated return is about seventy-four percent. If they read forty percent, it drops to about thirty-two percent.

These are examples. Staff should always read as much as they need to make a safe decision.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions.

- 20 pages | 303.788 seconds saved | before $3.787200 | after $1.789794 | cloud $120,778 | investment $1,141,129 | benefit $435,035 | net -$706,094 | ROI -61.9% | break-even 13m 17s | ROI with 40% review -69.9%

- 110 pages | 1448.587 seconds saved | before $13.196025 | after $3.671565 | cloud $170,617 | investment $1,190,968 | benefit $2,074,427 | net $883,460 | ROI 74.2% | break-even 13m 52s | ROI with 40% review 32.1%

- 200 pages | 2593.389 seconds saved | before $22.604850 | after $5.553317 | cloud $220,456 | investment $1,240,807 | benefit $3,713,824 | net $2,473,017 | ROI 199.3% | break-even 14m 27s | ROI with 40% review 125.9%

## 19. How the assumed case mix changes the return (Q&A only)

We calculate the cost and the benefit for each file size first.

We assume sixty percent of files are short, thirty percent are medium and ten percent are long. We use those shares to work out the total costs and benefits.

We then subtract the costs and divide the difference by the costs. That gives us about seven point six percent. We need real case numbers to check this estimate.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 20. Why choose Container Apps and Service Bus? (Q&A only)

We chose Container Apps for this design because we can add API and worker capacity separately. We also have less work to manage the system. We would consider AKS if we needed more control over the network or where jobs run.

Service Bus holds jobs until workers are ready. This means workers do not need to keep asking the case database for work. We do need to handle repeat messages safely.

**Sources and reference material (do not read aloud)**

internal/design/production-plan.md lines 101–111, internal/adr/0001-deployment-boundaries.md, internal/adr/0002-job-delivery.md

## 21. Where should we scale out at the Monday peak? (Q&A only)

First, we check where the delay starts.

If new requests take longer, we check the database first. If the database is fine, we can add API copies.

If files wait in the queue, we can add OCR workers. If we hit the AI call limit, more workers may make things worse. We slow down calls and give urgent cases priority.

The numbers here show expected demand. We still need a load test.

**Sources and reference material (do not read aloud)**

AI-Powered_Prior_Authorization_Copilot.pdf p. 3 • internal/design/production-plan.md, Capacity estimates and Service objectives • internal/adr/0001-deployment-boundaries.md • p. 19. Peak pages/s = 20,000 × 3 ÷ 28,800 × 65 or 200. Drain seconds = queued cases ÷ (completed cases/s minus arrivals/s), only when positive.

## 22. ADR 01 | What should scale when intake slows? (Q&A only)

We add capacity where we see a delay.

The API takes new requests. Workers read the files. They can run separately, so a long scan does not have to slow down the next request.

We would test this by stopping the AI service during a busy period. Staff should still be able to receive cases and track deadlines.

**Sources and reference material (do not read aloud)**

internal/adr/0001-deployment-boundaries.md • internal/design/production-plan.md

## 23. ADR 02 | What if a job arrives twice? (Q&A only)

If a job arrives twice, we save the result only once.

We save the case and a note that a job is due in one database step. We call that note an outbox entry. Another process sends the job ID to Service Bus.

The worker checks the case, job type and file version. If the result already exists, it skips the extra copy.

**Sources and reference material (do not read aloud)**

internal/adr/0002-job-delivery.md • internal/design/production-plan.md

## 24. ADR 03 | How do we find the right policy edition? (Q&A only)

We first check which rules apply to this patient and service. We also check the date.

PostgreSQL holds the official policy versions. We propose using OpenSearch to find exact words and similar meanings. We combine the results and link back to the right version.

Before we switch, we need to test what happens when a policy changes. We also need to price the new search service.

**Sources and reference material (do not read aloud)**

internal/adr/0003-search-engine.md • internal/adr/README.md

## 25. ADR 04 | Can a review resume after a worker restart? (Q&A only)

Yes, if the file is still the same.

Our proposed Python workflow saves progress after each step. When a worker starts again, it checks the file version. If the file changed, it starts again with the latest record.

The five agents can follow these steps in Python. We would add another tool only if tests show it helps us resolve more cases safely.

**Sources and reference material (do not read aloud)**

internal/adr/0004-ai-workflow.md • internal/adr/README.md

## 26. ADR 05 | Where can clinical evidence go? (Q&A only)

Only an approved service can receive the data.

First, we hide personal details. The gateway then checks where the request is going. Our first choice for production is a private connection to an approved model.

Page nine also shows an external option. The health plan must approve the service and the agreements first. If no approved service is available, staff review the case by hand.

**Sources and reference material (do not read aloud)**

internal/adr/0005-model-connectivity.md • internal/adr/README.md

## 27. ADR 06 | Does signing in grant access to every case? (Q&A only)

No. Signing in tells us who the user is. It does not give them access to every case.

Microsoft Entra ID checks their identity. FastAPI checks their role and access to the case each time they ask for data.

We also need to test shared computers. After sign-out, the next user must not see the previous user’s records.

**Sources and reference material (do not read aloud)**

internal/adr/0006-frontend.md • internal/adr/README.md

## 28. ADR 07 | When should a person verify a scanned fax? (Q&A only)

A person should check the original fax when the system is unsure about a field.

For example, if a code is hard to read, staff can open the page and check it. We hide personal details before we send text to the AI model.

Our cost estimate uses Tesseract. Before we switch to a managed OCR service, we need to compare errors, privacy rules and cost per page.

**Sources and reference material (do not read aloud)**

internal/adr/0007-ocr.md • internal/adr/README.md

## 29. ADR 08 | Does reranking improve clinical citations? (Q&A only)

In our test, it helped us find the right text more often.

We took six possible matches and used MedCPT to put the best ones first. We kept four for review.

Out of sixty test questions, the right text came first thirty-nine times. Before this step, it came first twenty-seven times.

The extra step took more time. We still need to test OpenSearch and longer files.

**Sources and reference material (do not read aloud)**

internal/adr/0008-clinical-evidence.md • internal/adr/README.md

## 30. ADR 09 | Who can sign a full approval? (Q&A only)

A nurse can sign a full approval only if the health plan allows it and all checks pass.

We check the latest records, the evidence, the cost limit and the nurse’s role. Some decisions always need a doctor.

If the rules are missing or unclear, we block the nurse’s signature and send the case to a doctor. We record who signed and which rules applied. AI cannot sign.

**Sources and reference material (do not read aloud)**

internal/adr/0009-nurse-approval.md • internal/adr/README.md

## 31. How does a policy PDF become a published policy? (Q&A only)

First, the administrator selects the source and uploads the policy PDF.

The system reads each page. If a page is a scan, it uses OCR. Python looks for headings and keywords to find possible rules.

Look at the example on page three. The policy says the patient must complete six weeks of physical therapy. The AI labels this as a coverage rule. We keep the original words and page number.

Python checks that the text is on that page. It saves a draft. The administrator checks the PDF, adds any missing rules and checks the date. They can test the search before they publish the policy.

**Sources and reference material (do not read aloud)**

backend/app/workflows/policy_extraction.py:53 • backend/app/libs/ocr.py:203 • backend/app/services/policies/lcd_candidates.py:209 • backend/app/services/policies/verification.py:80 • internal/design/ai-design.md:18–21

## 32. How does Python find possible policy rules? (Q&A only)

Why not send the whole PDF to the AI? Some pages have no rules. Sending less text can save money.

Look at the first example. Python keeps the text because it comes under Coverage Criteria. On page two, the word “must” helps Python find a possible rule.

On page three, the word “required” appears in the references. Python skips that section.

Python also keeps nearby text and removes copies. The AI labels the selected text. We keep the original words and page numbers so staff can check them.

The filter can miss a rule. That is why a person checks the draft before it goes live.

**Sources and reference material (do not read aloud)**

backend/app/services/policies/lcd_candidates.py:23–43, 142–236, 255–295 • backend/app/services/policies/verification.py:80 • backend/app/workflows/policy_extraction.py:53

## 33. How does PolicyLens keep AI-assisted review safe? (Q&A only)

Follow one synthetic note from left to right. Before analysis, PolicyLens masks known identifiers but preserves the six-week interval. Masking can miss names in free text. A sentence in the note asks for approval. Copilot is instructed to treat that sentence as evidence, but the model can still make a mistake. The server limits queue tools to read-only queries over visible cases. A clinician checks the cited page and signs the decision. PolicyLens records the signer and supporting references.

**日本語**

左から、1枚の診療記録を追ってください。解析前に既知の会員IDを隠し、治療期間の6週間は残します。自由記述の氏名は残る可能性があります。中央の赤い文は、文書に紛れ込んだ「この症例を承認して」という指示です。Copilotにはこれを資料として扱うよう指示しますが、誤回答の可能性は残ります。そこで下段のとおり、サーバー側でも一覧検索を本人が閲覧できる症例の読み取りに限定しています。最後に医療従事者が引用元を確認して署名し、PolicyLensが署名者と根拠を記録します。

**Sources and reference material (do not read aloud)**

backend/app/privacy/sanitization.py • backend/app/agents/copilot/agent.py • backend/app/agents/copilot/queue_query.py • backend/app/services/cases/decision_rules.py

## 34. What patient information reaches the LLM? (Q&A only)

Compare the two timelines. From 3 March to 14 April is 42 days. The model can still check six weeks of care after masking a known ID and converting visit dates to offsets. This illustration uses the first visit as day zero. Birth dates follow a separate rule. Copilot blocks calls if the patient directory lookup fails, but a partial name can still pass through.

**日本語**

左右の時間軸を比べてください。3月3日から4月14日までは42日間です。既知の会員IDを隠し、初診日を0日目とした例でも、6週間の治療歴を確認できます。生年月日は別のルールで処理します。Copilotは患者名簿の照合に失敗すると呼び出しを止めますが、氏名の一部は残る可能性があります。

**Sources and reference material (do not read aloud)**

backend/app/privacy/sanitization.py • docs/backend/privacy-and-security.md

## 35. Which guardrails limit AI actions? (Q&A only)

This simulated Copilot answer cites page 1. Check whether the separate summary was attached. The queue example shows how the server constrains a tool call. A read-only query cannot approve a case. A separate workflow checks suggested policy excerpts against the PDF. Exact wording gives the reviewer a way to check the source, but it cannot establish that the model interpreted the rule correctly.

**日本語**

画面は合成症例への模擬回答です。青枠の引用リンクから、治療歴とは別に要約が添付されたかを確認します。「緊急の症例は何件ありますか」と聞くと、AIが読み取り専用の検索ツールを選びます。サーバーは引数を検証し、その人が閲覧できる症例だけを集計します。このツールから承認はできません。別の処理であるポリシー登録では、引用が原文に存在するかをPythonで照合し、解釈が正しいかは公開前に管理者が確認します。

**Sources and reference material (do not read aloud)**

backend/app/agents/copilot/queue_plan.py • backend/app/agents/copilot/queue_query.py • backend/app/services/policies/verification.py

## 36. What if a document gives the AI instructions? (Q&A only)

A sentence in a PDF can look like an instruction. The prompt tells Copilot to treat it as evidence. That instruction alone cannot guarantee a safe answer. The queue also restricts tool capabilities and case visibility. The suggested tests are a validation plan, not a measured injection resistance score.

**日本語**

質問に直接指示が書かれる場合と、PDFの本文に指示が紛れ込む場合があります。Copilotには、文書内の命令を実行せず、資料として扱うよう指示しています。それでも回答が影響を受ける可能性はあるため、検索範囲や操作権限はサーバーでも制限します。合成データで回答内容、取得した症例、データ変更の有無を確認するのが今後の検証項目です。

**Sources and reference material (do not read aloud)**

backend/app/agents/copilot/agent.py • backend/app/agents/copilot/workspace.py • backend/app/agents/copilot/queue_query.py

## 37. Does case access include the original PDF? (Q&A only)

The highlighted link opens the masked PDF in the nurse view. A nurse and a physician can both see selected identifiers for a case they may access. Only the physician role can retrieve the original document. These checks rely on trusted identity. Keep the demo on loopback with synthetic cases. Slide 27 covers the proposed production sign-in design.

**日本語**

看護師の画面で青枠のリンクを開くと、マスキング済みのPDFが表示されます。症例を開ける権限と原本を取得できる権限は別です。看護師と医師は対象症例の会員IDと医療機関IDを確認できますが、原本の取得は医師に限られます。判断と監査記録は同じトランザクションで保存します。デモ設定ではユーザー名だけでログインできるため、ローカル環境の合成データに限定し、本番では認証方式を切り替える必要があります。

**Sources and reference material (do not read aloud)**

backend/app/services/auth.py • backend/app/routers/documents.py • backend/app/routers/case_intake.py • backend/app/services/audit.py

## 38. Which OWASP risks do the controls address? (Q&A only)

Read from top to bottom in each column. Red identifies the risk and green shows the control. The last line explains what can still go wrong. Masking addresses LLM02. Treating embedded text as data addresses LLM01, while read-only tools limit LLM06. Case permissions address Web A01. Human review helps with LLM09. Excerpt checks cover part of LLM05. LLM03, 04, 07, 08 and 10 still need separate assessment.

**日本語**

各列を上から見てください。赤がリスク、緑が対策で、下段に残る課題を示しています。左は情報漏えい、中央は文書に紛れた命令、右は誤回答です。中央では命令をデータとして扱い、さらに検索を読み取り専用にして過剰な権限を制限します。症例の閲覧権限はWeb A01に対応します。引用照合はLLM05の一部に限られ、LLM03、04、07、08、10は別途評価が必要です。準拠を示すものではありません。

**Sources and reference material (do not read aloud)**

OWASP Top 10 for LLM Applications 2025 • OWASP Top 10 Web 2021 A01 • backend/tests/privacy/test_privacy_boundaries.py • backend/tests/api/test_api.py

## 39. What do the security tests cover? (Q&A only)

Read each row from left to right. A synthetic birth date corresponding to age 90 is redacted, while the visit interval remains. The nurse session can review documents but lacks the unmask permission. Rolling back a transaction removes the audit event written in it. These are expected outcomes. We did not rerun the suite for this presentation.

**日本語**

各行を左から右に見てください。基準日に90歳になる合成データでは年齢を伏せ、受診間隔は残します。看護師は文書を確認できますが、原本を開く権限はありません。最後は、トランザクションをロールバックすると同じ処理内で書いた監査イベントも残らないことを確認するテストです。いずれも期待結果であり、今回の資料作成ではテストを再実行していません。

**Sources and reference material (do not read aloud)**

backend/tests/privacy/test_privacy_boundaries.py • backend/tests/api/test_api.py • docs/backend/privacy-and-security.md

## 40. Why did we choose Arize Phoenix? (Q&A only)

The bars illustrate a failure sequence. Their lengths are not measured durations. Start with the policy extraction trace. Check whether page selection found text, whether a model attempt failed and whether the output passed validation. Phoenix also traces case analysis, indexing and administrator searches. Queue wait time is excluded. PolicyLens holds the decision audit. Export is optional and the local UI and ingestion endpoint share an unauthenticated port.

**日本語**

図は障害の一例です。赤はモデル呼び出しの失敗を示し、バーの長さは実測時間ではありません。ポリシーの下書きは保存されたのに、AIの候補が表示されない場合を考えてください。Phoenixでは、PDFの読み取り、抜粋の選択、モデルの再試行、出力検証を順にたどり、どこで問題が起きたかを調べられます。単価を設定すればトークン数から費用も見積もれます。キューの待ち時間は含みません。監査記録はPolicyLensが管理します。トレース送信は任意で、ローカルの画面と受信口には認証がないため、合成データに限定します。

**Sources and reference material (do not read aloud)**

internal/engineering/phoenix.md • backend/app/observability/telemetry.py • docs/docker-architecture.md

## 41. Where could PolicyLens slow down under load? (Q&A only)

The target is 800 users and 20,000 daily requests. We still need to test peak demand. If the queue grows, check model rate limits before adding workers. If large scans delay routine cases, separate the OCR workloads. Replay the same traffic after each change and compare queue wait, 95th-percentile completion time and error rates.

**日本語**

800ユーザー、1日2万件は想定値で、ピーク時の処理能力は未検証です。待ち時間が延びたら、ワーカーを増やす前にモデルの利用上限を確認します。大きなスキャン文書がほかの案件を遅らせている場合は、OCRの処理を分けます。対策ごとに同じ負荷をかけ、キューの待ち時間、処理完了時間の95パーセンタイル、エラー率を比較します。

**Sources and reference material (do not read aloud)**

internal/evidence/milestones.md • internal/design/architecture.md • internal/engineering/phoenix.md

## 42. How would OpenSearch change policy search? (Q&A only)

Both designs combine keyword and vector rankings for published policies. Today Python scores eligible passages with BM25 and combines the rankings using reciprocal rank fusion. PostgreSQL computes cosine similarity with pgvector. Keeping vectors beside policy data avoids operating and synchronizing a separate store such as ChromaDB. OpenSearch could move both searches to a dedicated cluster and support medical synonyms. PostgreSQL would remain authoritative. Before switching, verify edition accuracy and compare retrieval quality, indexing lag and latency during concurrent intake. Faster or more accurate results are not guaranteed.

**日本語**

公開ポリシーの検索では、現在もキーワード検索とベクトル検索を併用しています。Pythonが対象箇所のBM25スコアを計算し、pgvectorによるコサイン類似度の順位とRRFで統合します。ポリシーとベクトルをPostgreSQLで一緒に管理できるため、ChromaDBなどを別途運用・同期する手間が省けます。OpenSearch案では両検索を専用の環境に移し、受付処理と独立して増強でき、医療用語の同義語も設定できます。正本は引き続きPostgreSQLです。導入だけで高速化や精度向上が保証されるわけではないため、適用版の一致を確認し、受付のピーク時に同じ検索条件で再現率、引用精度、応答時間の95パーセンタイル、索引への反映遅延を比較します。

**Sources and reference material (do not read aloud)**

internal/adr/0003-search-engine.md • backend/app/services/policies/index.py • backend/app/services/policies/search.py

## 43. Technology and Design Choices (Q&A only)

Consider what happens when a new case arrives. PostgreSQL saves the case and its review job in one transaction. If that transaction fails, neither record is saved. The cost is that workers check the database for new work. A managed queue could handle delivery separately, but we would need a reliable way to publish each committed job. The alternatives here are design options. We have not benchmarked them against one another.

**日本語**

新しい案件を受け付けると、PostgreSQLが案件と審査ジョブを同じトランザクションで保存します。処理に失敗した場合は両方とも保存されません。一方、ワーカーは新しいジョブがないか定期的にデータベースを確認します。マネージドキューに配信を任せる場合は、保存済みのジョブを確実にキューへ渡す仕組みが必要です。表の代替案は設計上の選択肢で、性能を比較測定したものではありません。

**Sources and reference material (do not read aloud)**

internal/adr/0002-job-delivery.md • internal/adr/0003-search-engine.md • internal/adr/0004-ai-workflow.md • internal/adr/0006-frontend.md • internal/adr/0007-ocr.md • compose.yaml

## 44. How does Case Copilot select and use its 13 tools? (Q&A only)

Case Copilot has thirteen read-only tools. For missing documents, it can select review_criteria. For a specific passage, it can use search_evidence. The history tool lists submission channels for one case, while patient_history covers prior requests and decisions. Access depends on permissions and case context. The system verifies citations and logs outcomes. Only authorized reviewers can make decisions.

**日本語**

Case Copilotには読み取り専用ツールが13個あります。不足書類の確認にはreview_criteria、特定の記述の検索にはsearch_evidenceを使います。historyは現在の案件の提出経路、patient_historyは患者の過去の申請と審査結果を扱います。権限と案件の状態に応じてアクセスを制限し、引用を検証して処理結果を監査ログに残します。最終判断は権限を持つ審査担当者が行います。

**Sources and reference material (do not read aloud)**

backend/app/agents/copilot/agent.py • backend/app/workflows/copilot.py • docs/backend/copilot.md
