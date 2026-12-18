# PolicyLens workbench

## Mobile review and keyboard navigation

Swipe the queue counts to see more filters. Open **Filters** to change urgency, status, assignment or sort order. Available fields depend on your role. Changes apply immediately. **Done** or Escape closes the panel and returns focus to the filter button.

In a case, swipe the panel names or use the arrow keys, Home and End. Press Enter or Space to open the focused panel. When available, **Go to decision** moves focus to the review form without recording a decision.

Run `node tests/queue-actions.mjs` and `node tests/case-policy.mjs` against a local frontend for keyboard, layout and selected contrast checks. The tests intercept API requests and do not establish WCAG conformance.

## Reviewer Notes

Open a case as a nurse or physician and select **Reviewer Notes**. Write up to 2,000 characters and select **Add note**. Notes appear oldest first with the author, role and UTC time. They are permanent and separate from the decision reason. Changing tabs keeps an unsaved draft. Changing accounts clears it.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/reviewer-notes.mjs` against a local frontend. The browser test mocks all API requests.

## Request more information

Select the relevant clinical items and choose **Generate AI draft**. The local model orders the records and chooses wording grounded in the published policy and unresolved findings. Review **AI draft** or **Template draft**, then choose **Create draft**. For a saved draft, **Add selected items** appends the preview. Check for duplicates and confirm the PDF requirement before signing.

Run `POLICYLENS_UI_URL=http://127.0.0.1:33281 POLICYLENS_DRAFT_CASE=<case-uuid> node tests/ai-draft.mjs` with a synthetic lumbar MRI case that has two unresolved document suggestions and no saved draft. This checks real model generation without issuing a request.

Apply Alembic revision `0007_clinical_drafts` before starting the API and worker. In Overview, an intake coordinator can select **Create draft** for missing attachments or a verified administrative gap. Nurses and physicians can also create requests directly from Overview using policy suggestions. Editing clears sign-off. For saved requests a clinician opens **Request drafts** from the queue, reviews the wording, response deadline and PDF requirement, signs and sends. Only the assigned provider sees the request in **Provider inbox**. Use **Submit response** on Overview to answer. A signed request pauses case edits and decisions until the provider responds. The decision deadline still applies.

Run `POLICYLENS_UI_URL=http://127.0.0.1:33281 node tests/information-requests.mjs` from the frontend directory against a disposable local demo. It creates and decides a synthetic case. The training plan has no applicable policy, so analysis returns the case for human review without requiring model inference. Set `POLICYLENS_BROWSER_EVIDENCE` to an output directory to capture the six training panels.

## Verify a FAX field during intake

For synthetic local data only, set `POLICYLENS_DEMO_FAX_PREVIEW=1` before starting the Compose stack. It defaults to off. On an open case choose **Overview → Extracted submission fields → View field** for a service code, a single diagnosis code or urgency. The API returns only the verified value crop. Other attachments, identifiers and full FAX pages are unavailable to intake.

If a field cannot be safely isolated, ask a clinical reviewer to verify it. Only select **Edit** and **Save changes** after verification. A service that could not be identified appears as **Service identification required**.

From the frontend directory, with the API and worker running on an isolated demo database, run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/fax-preview.mjs` using the actual UI port. This creates and corrects a two-page training request.

Next.js App Router and TypeScript. Reviewers use the queue and case workspace. System Admin opens the policy library at `/policies`. The workbench uses server-side demo accounts from FastAPI and does not use browser persistent storage for case data.

Choose a username and click **Sign in**. To change accounts, sign out first. Anyone with access to the demo can select an enabled account. Use only synthetic data in a trusted environment. Run `node tests/demo-login.mjs` against a local UI to exercise the username list, unavailable accounts and account changes with mock responses.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/policy-library.mjs` with a seeded local test database and a worker. It tests policy search, PDF viewing, upload and switching back to the queue. It leaves one synthetic draft.

For public and CMS drafts, filter **Source excerpts** by category or keyword. Choose **View page** to check the excerpt against the extracted text and **Open PDF** to inspect the original page. Check unclassified passages and missing requirements manually. Add relevant excerpts, edit or remove the selected criteria, and complete the policy details. **Save draft** keeps only the reviewed fields and selected criteria. Verify the saved version and check the confirmation box before publishing.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/policy-review.mjs` against a local frontend for a 200-page review scenario. All API calls, including publication, use mocked responses.

Run the API first, then install the dependencies with pnpm and run `pnpm dev`. The rewrite uses `POLICYLENS_API_ORIGIN` and defaults to `http://127.0.0.1:8000`. The target must include the port and omit the `/api` suffix. Set the origin before the Next.js build for production mode.

Use `pnpm typecheck` and `pnpm build` to verify the frontend. The queue supports new intake and role switching. The case workspace provides the authorized case fields, policy evidence links, supporting uploads, history, physician decisions, and case copilot.

Open **Copilot** from the bottom right. The chat overlays the workspace without moving the page. Select a suggested question to edit it before sending. Queue, policy library, policy detail and operations questions go to `POST /api/copilot`. The next question includes the previous response's context within that view. Case review uses `POST /api/cases/{id}/copilot` with the preceding question. Changing accounts or pages clears the visible conversation.

Queue questions cover all cases you can access, even when viewing a filtered table or inbox. The browser sends your time zone with each question. Try **Which cases have 6d left before deadline?**, then **Only expedited ones** and **How many?**. Select **Ask copilot** to submit each question. **Next page** requests more matches immediately. Use **New conversation** to clear the previous query before asking **Count cases by status**.

Use synthetic demo data only. Never enter real patient data in Copilot. The server uses a model and authorized tools to answer questions. **AI assisted** shows OpenAI or Ollama when the API reports the provider. **Results** indicates another page of an existing search. The **Next page** button sends `next_page: true` with the previous search context and does not call the model. **Clarification** explains what needs to change before a search can run.

If Copilot is unavailable, the browser displays the server message and keeps your question and last successful context. Select **Ask copilot** to retry. The browser never interprets questions or calculates local answers.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/review-assistance.mjs` against a local frontend to check the queue and case questions with mocked APIs.

With Chromium installed for Playwright and a fresh local synthetic deployment running, use `pnpm browser:smoke`. Set `POLICYLENS_UI_URL` for a non-default loopback port. The test creates one synthetic request and checks the queue, role changes, and provider boundary through the browser. Set `POLICYLENS_BROWSER_EVIDENCE` to save screenshots locally.

## Provider portal

Sign in as **Provider** and select **New Authorization Request**. The **Request form** submits the member ID, plan ID, service code, diagnosis codes and urgency under the signed-in provider. Separate multiple diagnosis codes with commas. Add a service date and 10-digit provider NPI when available to help match requests across channels. You can attach up to four supporting PDFs of at most 40 MiB each.

Enter **Plan ID** and select **Service / Procedure** to preview **Required documents**. Try `DEMO-HEALTH` and search for `Lumbar MRI` or `SYN-SVC-001`. Click a result or use the arrow keys and Enter. The picker lists the 20 synthetic services in the demo manifest. Publishing policies does not update this list. Choose supporting PDFs and match each requested record to a file. You can select the same PDF more than once. Changing the plan, editing the service or replacing files clears the matches.

If any records are unassigned or the list is uncertain, choose **Review documents** to return or **Submit anyway** to proceed. The checklist stays in the browser. The worker checks the submitted documents after receipt. To test the checklist and the unavailable-service path, run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/document-checklist.mjs` on a disposable local demo.

Select **Submit request**, then **View case**. Check the reference, service and decision deadline. **Import JSON (test)** supports demo fixtures and integration checks. The intake coordinator still starts with **New intake** and **FAX PDF**.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/provider-portal.mjs` from the frontend directory against a disposable demo. This creates a synthetic request, verifies its PDF, retries the same submission through JSON import and checks access from another provider.

Manual checks:

1. Choose the intake demo account, open **New intake**, and submit a synthetic FAX PDF or portal JSON object. For portal fixtures, add referenced case PDFs using **Supporting PDFs**. To check cross-channel matching, use the same provider account, member, service code, service date, provider NPI and diagnosis codes in both submissions. Once OCR finishes, open **View case** to check the combined record. For ambiguous matches, open the newer case as intake and use **Compare case** under **Possible duplicate** before choosing **Merge cases** or **Keep separate**. Run `node tests/duplicate-review.mjs` against a local UI to check these controls with synthetic API responses.
2. Open the returned case. Under **Extracted submission fields**, select **Edit** beside each field to correct, enter verified values and select **Save changes** or **Documents** to add a PDF. Switch to a nurse or physician, open **Policy & evidence**, and select a citation to preview its source page.

   Service code, urgency and diagnosis codes show the current values. Enter multiple diagnosis codes separated by commas. **On file** means a value is stored but masked. Leave the input blank to keep it, or enter a verified replacement. **Discard changes** restores the current values. A single save sends only the changed fields and queues one new analysis.
3. Open Copilot at the bottom right and try the suggested questions, then switch to the physician to record a decision. For high-cost cases, switch to the second physician account to complete review.
4. Sign out, sign in as the second provider and reopen the prior case. Verify that the workbench presents the API's authorization result without rendering the prior case.
