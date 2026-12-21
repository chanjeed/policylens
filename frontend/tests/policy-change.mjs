import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 375, height: 812 } });
  page.setDefaultTimeout(7000);
  const previous = { record_id: "old", id: "SYN-009", title: "Wound Care", version: "1" };
  const current = { ...previous, record_id: "new", version: "1-eval1215", effective_date: "2026-12-12" };
  const entry = {
    id: "demo", status: "ready", document_version: 1, analysis_status: "completed",
    ai_recommendation: "approve", recommendation_source: "scripted", policy_version: "1", applied_policy: previous,
    policy_change: { reason: "edition_changed", previous_status: "retired", current, can_reanalyze: true },
  };
  const posts = [];
  const button = name => page.getByRole("button", { name, exact: true });
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/session") return route.fulfill({ json: {
      role: "physician", account: "physician", capabilities: ["review_documents", "decide", "retry_analysis"],
    } });
    if (request.method() === "POST") {
      posts.push([path, request.postDataJSON()]);
      if (posts.length === 1) return route.fulfill({ status: 409, json: {} });
      Object.assign(entry, { status: "received", document_version: 2, analysis_status: "queued",
        ai_recommendation: null, applied_policy: null, policy_change: null });
      return route.fulfill({ status: 202, json: { document_version: 2, analysis_status: "queued" } });
    }
    return route.fulfill({ json: entry });
  });
  await page.goto("/cases/demo");
  const warning = page.getByRole("region", { name: "Policy version changed" });
  await warning.getByText(/Version 1 .*retired/).waitFor();
  await warning.getByText(/1-eval1215/).waitFor();
  await page.getByRole("heading", { name: "Manual review required", exact: true }).waitFor();
  await page.locator(".recommendation").getByText("Verify policy").waitFor();
  assert.equal(await page.locator(".recommendation").getByText(/Approve|Scripted demo/).count(), 0);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator("#outcome").selectOption("approved");
  await page.locator("#decision-reason").fill("Synthetic decision");
  await button("Record decision").click();
  await page.getByRole("dialog").getByText(/Verify the policy before signing/).waitFor();
  await button("Back to editing").click();
  page.once("dialog", dialog => dialog.dismiss());
  await button("Re-analyze case").click();
  assert.equal(posts.length, 0);
  page.on("dialog", dialog => dialog.accept());
  await button("Re-analyze case").click();
  await warning.getByText(/case or policy changed/).waitFor();
  await button("Re-analyze case").click();
  await page.getByText(/AI analysis is queued/).waitFor();
  assert.deepEqual(posts, Array(2).fill(["/api/cases/demo/analysis/reanalyze", {
    document_version: 1, policy_record_id: "new",
  }]));
  assert.equal(await warning.count(), 0);
  assert.equal(await page.locator("#decision-reason").inputValue(), "Synthetic decision");
  assert(await button("Record decision").isDisabled());
  Object.assign(entry, { status: "ready", analysis_status: "completed", applied_policy: current,
    policy_version: current.version, ai_recommendation: "approve", recommendation_source: "model" });
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  await page.getByRole("heading", { name: "AI recommendation", exact: true }).waitFor();
  assert.equal(await page.getByText(/Model-assisted|Scripted demo|Manual review required/).count(), 0);
  assert.equal(await button("Re-analyze case").count(), 0);
  Object.assign(entry, { applied_policy: null, policy_version: null, status: "needs_review",
    policy_change: { reason: "new_match", previous_status: null, current, can_reanalyze: true } });
  await page.reload();
  const first = page.getByRole("region", { name: "Re-analysis required" });
  await first.getByText(/No policy matched/).waitFor();
  await button("Re-analyze case").click();
  await page.getByText(/AI analysis is queued/).waitFor();
  assert.deepEqual(posts.at(-1)[1], { document_version: 2, policy_record_id: "new" });
  assert.equal(await first.count(), 0);
  console.log("PASS optional policy re-analysis, cancel, conflict, queued and completed");
} finally {
  await browser.close();
}
