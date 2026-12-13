# PolicyLens workbench

Next.js App Router and TypeScript. Reviewers use the queue and case workspace. System Admin opens the policy library at `/policies`. The workbench uses server-side demo accounts from FastAPI and does not use browser persistent storage for case data.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/policy-library.mjs` with a seeded local test database and a worker. It tests policy search, PDF viewing, upload and switching back to the queue. It leaves one synthetic draft.

Run the API first, then install the dependencies with pnpm and run `pnpm dev`. The rewrite uses `POLICYLENS_API_ORIGIN` and defaults to `http://127.0.0.1:8000`. The target must include the port and omit the `/api` suffix. Set the origin before the Next.js build for production mode.

Use `pnpm typecheck` and `pnpm build` to verify the frontend. The queue supports new intake and role switching. The case workspace provides the authorized case fields, policy evidence links, supporting uploads, history, physician decisions, and case copilot.

With Chromium installed for Playwright and a fresh local synthetic deployment running, use `pnpm browser:smoke`. Set `POLICYLENS_UI_URL` for a non-default loopback port. The test creates one synthetic request and checks the queue, role changes, and provider boundary through the browser. Set `POLICYLENS_BROWSER_EVIDENCE` to save screenshots locally.

## Provider portal

Sign in as **Provider** and select **New Authorization Request**. The **Request form** submits the member ID, plan ID, service code, diagnosis codes and urgency under the signed-in provider. Separate multiple diagnosis codes with commas. Add a service date and external request ID when available. Reuse an external ID only to match the same request from the same provider. You can attach up to four supporting PDFs of at most 40 MiB each.

Enter **Plan ID** and **Service code** to preview **Required documents**. Try `DEMO-HEALTH` and `SYN-SVC-001` with the demo catalog. Choose supporting PDFs and match each requested record to a file. You can select the same PDF more than once. Changing either code or replacing files clears the matches.

If any records are unassigned or the list is uncertain, choose **Review documents** to return or **Submit anyway** to proceed. The checklist stays in the browser. The worker checks the submitted documents after receipt. To test the checklist and the unavailable-service path, run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/document-checklist.mjs` on a disposable local demo.

Select **Submit request**, then **View case**. Check the reference, service and decision deadline. **Import JSON (test)** supports demo fixtures and integration checks. The intake coordinator still starts with **New intake** and **FAX PDF**.

Run `POLICYLENS_UI_URL=http://127.0.0.1:3000 node tests/provider-portal.mjs` from the frontend directory against a disposable demo. This creates a synthetic request, verifies its PDF, retries the same submission through JSON import and checks access from another provider.

Manual checks:

1. Choose the intake demo account, open **New intake**, and submit a synthetic FAX PDF or portal JSON object. For portal fixtures, add referenced case PDFs using **Supporting PDFs**. To check cross-channel deduplication, use the same external request and provider IDs in both submissions.
2. Open the returned case. Under **Correct an intake field**, change the verified values and select **Save changes** or **Documents** to add a PDF. Switch to a nurse or physician, open **Policy & evidence**, and select a citation to preview its source page.

   Service code, urgency and diagnosis codes show the current values. Enter multiple diagnosis codes separated by commas. **On file** means a value is stored but masked. Leave the input blank to keep it, or enter a verified replacement. **Discard changes** restores the current values. A single save sends only the changed fields and queues one new analysis.
3. Try both copilot prompts, then switch to the physician to record a decision. For high-cost cases, switch to the second physician account to complete review.
4. Sign out or switch to the second provider and reopen the prior case. Verify that the workbench presents the API's authorization result without rendering the prior case.
