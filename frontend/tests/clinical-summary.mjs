import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 375, height: 812 } });
  page.setDefaultTimeout(10000);
  const excerpt = { document_id: "chart", page: 3, text: "Physical therapy for three weeks." };
  const entry = {
    id: "synthetic", status: "ready", document_version: 2,
    received_at: "2026-10-01T10:00:00Z", clinical_summary: [excerpt],
  };
  let role = "nurse";
  await page.route("**/api/session", route => route.fulfill({
    json: { account: role, role, capabilities: role === "nurse" ? ["review_documents"] : [] },
  }));
  await page.route("**/api/cases/synthetic", route => route.fulfill({ json: entry }));
  await page.route("**/api/cases/synthetic/documents/chart", route => route.fulfill({ status: 204 }));
  const summary = page.getByRole("region", { name: "Clinical summary" });
  await page.goto("/cases/synthetic");
  await summary.getByText(excerpt.text).waitFor();
  await summary.getByRole("button", { name: "Source · p. 3" }).click();
  const preview = page.getByRole("region", { name: "Evidence preview" });
  await preview.getByTitle("Evidence page 3").waitFor();
  assert.equal(await preview.getByRole("link").getAttribute("href"), "/api/cases/synthetic/documents/chart#page=3");

  for (const [account, items] of [["provider", [excerpt]], ["intake", [excerpt]], ["nurse", []], ["nurse", undefined]]) {
    role = account;
    entry.clinical_summary = items;
    await page.reload();
    await page.getByRole("heading", { name: "Case overview" }).waitFor();
    assert.equal(await summary.count(), 0);
    assert.equal(await page.getByText(excerpt.text).count(), 0);
  }
  console.log("PASS clinical summary, masked source page, role boundaries and absent summaries");
} finally {
  await browser.close();
}
