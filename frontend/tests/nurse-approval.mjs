import { mockAccounts } from "./mock-accounts.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  const entry = { id: "synthetic", document_version: 3, status: "in_review", received_at: "2026-10-01T10:00:00Z" };
  const capabilities = ["review_documents"];
  const signatures = [];
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/session") return route.fulfill({ json: { role: "nurse", account: "nurse", capabilities } });
    if (path === "/api/cases/synthetic/decisions") {
      signatures.push(request.postDataJSON());
      entry.final_decision = entry.status = "approved";
    } else assert.equal(path, "/api/cases/synthetic");
    return route.fulfill({ json: entry });
  });
  const approve = page.getByRole("button", { name: "Approve", exact: true });
  await mockAccounts(page);
  await page.goto("/cases/synthetic");
  await page.getByRole("heading", { name: "Case overview" }).waitFor();
  assert.equal(await approve.count(), 0);
  capabilities.push("approve_clear");
  await page.reload();
  await page.getByText(/Approval eligibility is unavailable/).waitFor();
  assert(await approve.isDisabled());
  entry.nurse_approval_blocker = "Requires physician review.";
  await page.reload();
  await page.getByText(entry.nurse_approval_blocker).waitFor();
  assert(await approve.isDisabled());
  const jump = page.getByRole("button", { name: "Go to decision" });
  assert.equal(await jump.count(), 0);
  entry.nurse_approval_blocker = null;
  entry.ai_recommendation = "approve";
  await page.setViewportSize({ width: 375, height: 812 });
  await page.reload();
  await approve.waitFor();
  const rect = await jump.boundingBox();
  assert(rect.height >= 44 && rect.y > 720);
  assert(rect.x + rect.width < (await page.locator(".copilot-toggle").boundingBox()).x);
  await jump.click();
  await page.locator("#decision-heading:focus").waitFor();
  assert.equal(await page.getByLabel("Outcome", { exact: true }).count(), 0);
  assert.equal(signatures.length, 0);
  await approve.click();
  await page.getByRole("button", { name: "Back to editing" }).click();
  assert.equal(signatures.length, 0);
  await approve.click();
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await approve.waitFor({ state: "detached" });
  assert.deepEqual(signatures, [{ outcome: "approved", reason: "", document_version: 3 }]);
  console.log("PASS nurse capability, unavailable eligibility, blocker and explicit approval");
} finally {
  await browser.close();
}
