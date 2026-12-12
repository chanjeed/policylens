# PolicyLens workbench

Next.js App Router and TypeScript. The two screens are the review queue and the case workspace. The workbench uses server-side demo accounts from FastAPI and does not use browser persistent storage for case data.

Run the API first, then install the dependencies with pnpm and run `pnpm dev`. The rewrite uses `POLICYLENS_API_ORIGIN` and defaults to `http://127.0.0.1:8000`. The target must include the port and omit the `/api` suffix. Set the origin before the Next.js build for production mode.

Use `pnpm typecheck` and `pnpm build` to verify the frontend. The queue supports new intake and role switching. The case workspace provides the authorized case fields, policy evidence links, supporting uploads, history, physician decisions, and case copilot.

With Chromium installed for Playwright and a fresh local synthetic deployment running, use `pnpm browser:smoke`. Set `POLICYLENS_UI_URL` for a non-default loopback port. The test creates one synthetic request and checks the queue, role changes, and provider boundary through the browser. Set `POLICYLENS_BROWSER_EVIDENCE` to save screenshots locally.

Manual checks:

1. Choose the intake demo account, open **New intake**, and submit a synthetic FAX PDF or portal JSON object. For portal fixtures, add referenced case PDFs using **Supporting PDFs**. To check cross-channel deduplication, use the same external request and provider IDs in both submissions.
2. Open the returned case. Use **Correct an intake field** for an extracted value or **Documents** to add a PDF. Switch to a nurse or physician, open **Policy & evidence**, and select a citation to preview its source page.
3. Try both copilot prompts, then switch to the physician to record a decision. For high-cost cases, switch to the second physician account to complete review.
4. Sign out or switch to the second provider and reopen the prior case. Verify that the workbench presents the API's authorization result without rendering the prior case.
