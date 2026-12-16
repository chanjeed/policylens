import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 375, height: 812 } });
  page.setDefaultTimeout(10000);
  const context = {
    age: 48, gender: "Female", total: 8,
    patient_id: "hidden-id", patient_name: "Hidden Name",
    decisions: Array.from({ length: 5 }, (_, i) => ({
      decision_date: `2026-09-0${5 - i}T10:00:00Z`,
      service_name: `Therapy ${5 - i}`, decision: i ? "approved" : "denied",
      reason: i ? "Criteria satisfied." : "Missing referral.",
    })),
  };
  let session, patient;
  let identifierRequests = 0;
  let denied = false;
  await page.route("**/api/**", route => route.fulfill({ status: 404 }));
  await page.route("**/api/cases/synthetic/identifiers", route => {
    identifierRequests++;
    return route.fulfill(denied ? { status: 403, json: {} } : {
      json: { member_id: "SYN-ID-01", provider_id: "PROVIDER-01" },
    });
  });
  await page.route("**/api/session", route => route.fulfill({ json: session }));
  await page.route("**/api/cases/synthetic", route => route.fulfill({ json: {
    id: "synthetic", status: "ready", document_version: 2,
    fields: { member_id: { value: "[redacted]" }, provider_id: { value: "[redacted]" } },
    received_at: "2026-10-01T10:00:00Z", patient_context: patient,
  } }));
  async function open(role, data, capabilities = ["review_documents", "copilot"]) {
    session = { account: role, role, capabilities };
    patient = data;
    await page.goto("/cases/synthetic");
    await page.getByRole("heading", { name: "Case overview" }).waitFor();
    assert.doesNotMatch(await page.locator("body").innerText(), /hidden-id|Hidden Name/);
    assert.equal(await page.getByRole("heading", { name: "Restricted identifiers" }).count(), 0);
  }
  const card = page.getByRole("region", { name: "Patient context" });
  const prompt = "What prior authorization decisions did this patient have?";
  await open("nurse", context);
  await card.waitFor();
  assert.doesNotMatch(await card.innerText(), /synthetic data/i);
  for (const value of ["48", "Female", "Latest 5 of 8 decisions before case receipt"]) {
    await card.getByText(value, { exact: true }).waitFor();
  }
  const rows = card.getByRole("listitem");
  assert.equal(await rows.count(), 5);
  assert.match(await rows.first().innerText(), /Therapy 5.*Denied.*Sep 5, 2026.*Missing referral/s);
  assert.match(await rows.last().innerText(), /Therapy 1.*Approved/s);
  await page.getByRole("button", { name: "Copilot", exact: true }).click();
  await page.getByRole("button", { name: prompt }).click();
  assert.equal(await page.getByLabel("Question", { exact: true }).inputValue(), prompt);

  await open("physician", { age: null, gender: "Female", total: 0, decisions: [] });
  await card.getByText("Unknown").waitFor();
  await card.getByText("0", { exact: true }).waitFor();
  assert.equal(await rows.count(), 0);
  const values = page.locator(".field-grid dd");
  assert.equal(identifierRequests, 0);
  assert.equal(await values.filter({ hasText: "[redacted]" }).count(), 2);
  await open("nurse", context, ["review_documents", "view_case_ids"]);
  await values.filter({ hasText: "SYN-ID-01" }).waitFor();
  await values.filter({ hasText: "PROVIDER-01" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Reveal" }).count(), 0);
  const allowedCount = identifierRequests;
  await open("physician", context, ["review_documents", "unmask"]);
  assert.equal(identifierRequests, allowedCount);
  assert.equal(await values.filter({ hasText: "[redacted]" }).count(), 2);
  denied = true;
  await open("physician", context, ["review_documents", "view_case_ids", "unmask"]);
  await page.getByText("Could not load member and provider IDs.").waitFor();
  assert.equal(await values.filter({ hasText: "[redacted]" }).count(), 2);
  assert.doesNotMatch(await page.locator("body").innerText(), /SYN-ID-01|PROVIDER-01/);
  for (const role of ["intake", "provider", "systemadmin"]) {
    await open(role, context);
    assert.equal(await card.count(), 0);
  }
  await open("nurse", context, []);
  assert.equal(await card.count(), 0);
  await open("nurse", undefined);
  assert.equal(await card.count(), 0);
  await page.getByRole("button", { name: "Copilot", exact: true }).click();
  await page.getByLabel("Question", { exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: prompt }).count(), 0);
  console.log("PASS synthetic patient context, prior decisions, Copilot prompt and reviewer access");
} finally {
  await browser.close();
}
