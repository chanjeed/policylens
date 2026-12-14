import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();

try {
  const page = await browser.newPage({ viewport: { width: 375, height: 820 } });
  page.setDefaultTimeout(12000);
  const ago = seconds => new Date(Date.now() - seconds * 1000).toISOString();
  const policy = {
    id: "synthetic", filename: "sample.pdf", status: "pending", revision: 1,
    created_at: ago(1800), error_code: null, pages: [], history: [], index_status: "inactive",
    definition: {
      source: "synthetic", title: "", plan_id: "", policy_id: "", service_type: "",
      service_codes: [], version: "", effective_date: "", criteria: [], limitations: "", scope: "",
    },
  };
  const update = fields => Object.assign(policy, fields, { revision: policy.revision + 1 });
  await page.route("**/api/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/session") {
      return route.fulfill({ json: { account: "systemadmin", capabilities: ["manage_policies"] } });
    }
    if (path === "/api/policies") return route.fulfill({ json: { policies: [policy] } });
    if (path === "/api/policies/synthetic/pdf") return route.fulfill({ status: 204 });
    if (path === "/api/policies/synthetic/retry") {
      assert.equal(route.request().method(), "POST");
      update({ status: "pending", error_code: null });
    }
    return route.fulfill({ json: policy });
  });

  await page.goto(new URL("/policies", base).href);
  await page.getByText("Waiting for a worker").waitFor();
  update({ status: "extracting", extraction_stage: "reading", extraction_started_at: ago(20) });
  await page.getByText("Reading PDF").waitFor();
  await page.getByRole("link", { name: "sample.pdf" }).click();
  await page.getByText(/not enough history/).waitFor();
  const timer = page.getByRole("timer");
  assert.match(await timer.innerText(), /Elapsed 0m/);
  update({ extraction_stage: "analyzing", extraction_stage_started_at: ago(5), estimated_duration_seconds: 120 });
  await page.getByText(/Attempt 1 of 2/).waitFor();
  assert.match(await timer.innerText(), /About .* left/);
  await page.getByText(/Attempt timeout in 2m/).waitFor();
  update({ extraction_timeout_seconds: 600, extraction_batch: 2, extraction_batch_count: 4 });
  await page.getByText(/Batch 2 of 4/).waitFor();
  await page.getByText(/Attempt timeout in 9m/).waitFor();
  update({ extraction_stage: "retrying", extraction_started_at: ago(620), extraction_stage_started_at: ago(1) });
  await page.getByText(/Retrying automatically/).waitFor();
  await page.getByText(/Taking longer than usual/).waitFor();
  await page.getByText(/Attempt timeout in 9m/).waitFor();
  update({ extraction_started_at: ago(1220), extraction_stage_started_at: ago(601) });
  await page.getByText(/Waiting for status update/).waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  update({ status: "draft", error_code: "suggestions_timeout", pages: ["Sample"] });
  await page.getByText(/AI extraction timed out twice/).waitFor();
  await page.getByRole("button", { name: "Retry extraction" }).click();
  await page.getByText("Waiting for a worker").waitFor();
  update({ status: "draft" });
  await page.getByText("Draft ready · sample.pdf").waitFor();
  assert.equal(await timer.count(), 0);
  console.log("Policy progress, timeout, retry and completion passed.");
} finally {
  await browser.close();
}
