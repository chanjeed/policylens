# PolicyLens | Speaker notes

Allow 11 minutes for slides 1–12 and 5 minutes for the demo. Aim for about 100 words per minute. Pause at each diagram. Slides 13–30 are for questions only.

## 1. Introduction and prior authorization

0:00 – 0:40

Hello everyone. Today, I’ll show you how PolicyLens helps review medical requests.

For example, a doctor orders an MRI. The patient may need approval from their health plan before the scan. In the US, we call this prior authorization, or PA.

The doctor sends the request and medical records. The health plan checks its rules. PolicyLens helps the team find the facts. A nurse or doctor makes the decision.

## 2. Review teams face heavy workloads and tight deadlines

0:40 – 1:30

Let’s look at a health plan with four million members. Three numbers show the size of the job.

First, the plan gets twenty thousand requests a day. Some arrive online. Others come by fax.

Second, one request can include twenty to two hundred pages. A nurse may need only a few lines.

Third, there are deadlines. Under this rule, urgent cases usually have a limit of seventy-two hours. Standard cases have seven calendar days.

Let’s see where the work slows down.

## 3. Staff retype requests and search records by hand

1:30 – 2:30

Start at the top left. A clinic sends a fax to request an MRI of the lower back.

Look at the first red box. Staff read the fax and type in the patient and test details. Then they check the records.

The notes say the patient had physical therapy. But when did it start? The date is missing.

Follow the dashed arrows. Staff ask the clinic and wait for a reply. Then they check the new records.

A nurse looks for the facts and checks the plan’s rules. In this case, a doctor makes the final decision.

Let’s see how AI can help.

## 4. PolicyLens extracts details and links evidence to criteria

2:30 – 3:30

Here’s the same MRI request with PolicyLens. Look at the green boxes.

First, AI reads the fax and fills in the details. If a code is hard to read, staff check the original fax.

Next, AI spots the missing dates. It writes a message asking the clinic for them. A staff member checks the message and sends it. The reply goes into the same case.

Now the nurse can click a link for each rule. The link opens the page with the evidence. The nurse reads it and checks the facts.

AI cannot deny a request on its own. The doctor still signs the decision.

## 5. Three technologies support the MRI review

3:30 – 4:00

Three tools help with this case.

First, OCR turns the fax into text we can search.

Next, RAG finds the right policy and the therapy note on page three.

Finally, AI writes a question about the missing date. Staff check it before they send it.

How do these tools work together?

## 6. A background worker processes records while intake stays open

4:00 – 5:00

Let’s follow the MRI request from left to right.

FastAPI saves the case in PostgreSQL. A Python worker reads the files in the background. Staff can take the next request right away.

We run OCR and search locally. Look at the green dashed line. For this demo, we use test data and hide personal details.

When we turn on the OpenAI API, we try it first. If it times out or hits a limit, we can try Ollama locally.

If masking fails or a safety check blocks the request, we stop. A person checks the backup model’s findings.

## 7. Reviewers can trace an answer back to the record

5:00 – 6:00

The nurse can check where each answer comes from.

First, OCR reads the scan. The worker hides personal details. A search model called MedCPT helps find the most useful parts of the record.

In our example, it finds the therapy note. The worker saves the result with a link to the page.

Now follow the green line. The nurse asks Copilot, “What’s missing for this MRI?”

Copilot can search the record. It cannot change it. It asks the nurse to check for a separate care summary.

This works with test cases. What would we need to run it for a health plan?

## 8. From a working prototype to a production-ready architecture

6:00 – 6:45

Can the system handle twenty thousand requests a day? We still need to test that.

Today, Ollama can help if an OpenAI call times out. But the whole demo runs on one machine. If that machine fails, both intake and review stop.

For production, we plan to run these tasks separately. We can add resources where we need them. We also need to test our privacy controls.

Let’s look at the Azure design.

## 9. Intake and AI processing can scale independently

6:45 – 8:00

Start on the left. Staff sign in with Microsoft Entra ID. Application Gateway sends requests to the web and API services.

What happens if many large PDFs arrive at once?

Blob Storage keeps the files. Service Bus puts the jobs in a queue. Workers take jobs when they are ready. We can add more workers while staff keep taking new requests.

On the right, we plan to keep a second database in another zone. We still need to test what happens if the first one fails.

Private connections help protect internal services. The AI gateway controls where we send data. Before using real patient records, we need the right agreements and privacy checks.

Now let’s look at how the agents work together.

## 10. Moving evidence rechecks ahead of human review

8:00 – 9:00

Who asks for a second check?

Today, the nurse can ask Copilot to find a missing therapy date. The nurse starts the search and waits for the answer.

Now follow the green arrow. In our proposed design, the Policy Agent asks the Clinical Agent to check again. This happens before the nurse opens the case.

We allow one extra check for each unclear point. The nurse still reviews the evidence.

An extra AI call takes time and costs money. It may save the nurse time. We need to measure both.

Now let’s see the demo.

## Demo | 9:00–14:00

Play [the recording](../05-demo/PolicyLens_Screen_Only.mp4). Follow the [five-minute demo script](../05-demo/PolicyLens_Screen_Only_Notes.md).

## 11. Estimated staff time

14:00 – 15:00

How much time could a nurse save? Let’s use the middle column.

The file has a hundred and ten pages. For this estimate, we assume the nurse reads every page without AI.

With AI, we assume the nurse reads a summary and checks twenty-two pages. The nurse can always read more.

We include time to check the rules, write a message and make a decision. The total falls from about thirty-three minutes to nine.

We timed the screen actions. We still need to measure how long nurses spend reading. That’s a key question for the pilot.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions.

## 12. First-year economics

15:00 – 16:00

Could the plan cover its costs in the first year?

We assume six in ten files are short, three are medium and one is long. We would start small and add more teams over time.

We estimate a saving of fourteen minutes and thirty-six seconds per case with AI. We need to save thirteen minutes and thirty-five seconds to cover our costs.

That gives us an estimated return of seven point six percent. One extra minute of review brings it close to zero.

I suggest we start with long files. Let’s check time, quality and deadlines before we expand.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions.

## 13. What changes in the review workflow? (Q&A only)

We expect the biggest time saving to come from reading fewer pages.

Staff also check six fields instead of typing them. They still check three rules and make the final decision.

We allow extra time for mistakes. In our test, AI put fourteen cases on hold by mistake. We assume each one takes two extra minutes. We need to check that with staff.

**Sources and reference material (do not read aloud)**

CAQH Index 2022 pp. 21, 22, 50 • https://www.caqh.org/sites/default/files/2022-caqh-index-report%20FINAL%20SPREAD%20VERSION.pdf • https://www.onetonline.org/link/summary/43-9041.00 • docs/customer/02-business/PolicyLens_Weighted_ROI.html • internal/design/business.md L196–209 • backend/evals/final-20261215.md • Rates checked 17 Dec 2026. Azure Retail Prices API https://prices.azure.com/api/retail/prices (armRegionName eq 'eastus', priceType eq 'Consumption', USD). https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices • https://developers.openai.com/api/docs/pricing/ • https://www.onetonline.org/link/summary/15-1244.00 • backend/evals/issue-5-20261215.csv • backend/app/libs/ocr.py • internal/evidence/assessment-performance.md lines 31–35 • AI-Powered_Prior_Authorization_Copilot.pdf pp. 1–3 • internal/design/ai-design.md lines 246–282 • scripts/review_demo.py MRI-1042 • dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf • 2025 U.S. medians, O*NET: https://www.onetonline.org/link/summary/15-1252.00, https://www.onetonline.org/link/summary/15-2051.00, https://www.onetonline.org/link/summary/15-1212.00, https://www.onetonline.org/link/summary/29-1141.00. Staffing, adoption, reading share and overhead are scenario assumptions. • internal/design/business.md lines 196–209

## 14. What did the prototype actually measure? (Q&A only)

We timed the software. We did not time nurses.

We tested three file sizes. For each size, we ran five tests after a warm-up. Opening a link and switching tabs took about a fifth of a second.

We gave the test screen the correct link. The test tells us how fast the screen responds. It cannot tell us if AI found the right page.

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

We used test results to estimate AI costs. The actual number of AI calls may change.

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
