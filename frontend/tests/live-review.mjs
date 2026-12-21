import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert.ok(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const pdf = await readFile(new URL("../../dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-E.pdf", import.meta.url));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  const post = async (url, data) => {
    const response = await page.request.post(url, { data });
    assert.ok(response.ok(), url + " " + response.status());
    return response.json();
  };
  await post("/api/session", { username: "provider" });
  const externalId = "REVIEW-" + randomUUID().slice(0, 8);
  const intake = await post("/api/intakes/json", {
    external_id: externalId, member_id: "SYN-REVIEW-01", provider_id: "provider-demo",
    plan_id: "DEMO-HEALTH", service_code: "SYN-SVC-001", diagnosis_codes: ["M54.50"],
    urgency: "expedited", documents: [{filename:"clinical.pdf", content_base64:pdf.toString("base64")}],
  });
  assert.equal(Date.parse(intake.due_at) - Date.parse(intake.received_at), 72 * 3600000);
  assert.ok((await page.request.delete("/api/session")).ok());
  await post("/api/session", { username: "physician" });
  const path = "/cases/" + intake.id;
  const deadline = Date.now() + 300000;
  let record;
  do {
    const response = await page.request.get("/api" + path);
    assert.equal(response.status(), 200);
    record = await response.json();
    if (record.criteria?.length) break;
    await new Promise(resolve => setTimeout(resolve, 3000));
  } while (Date.now() < deadline);
  assert.deepEqual(record.criteria?.map(c => c.status), ["met", "met", "unclear"]);
  await page.goto(path);
  await page.getByText("Decision deadline", { exact: true }).waitFor();
  const tab = name => page.getByRole("button", { name, exact: true }).click();
  await tab("Policy & evidence");
  await page.locator("blockquote").filter({ hasText: "six completed weeks" }).waitFor();
  await page.getByRole("button", { name: /Evidence · p. 1/ }).first().click();
  await page.getByRole("heading", { name: "Evidence · page 1" }).waitFor();
  const masked = await page.request.get(await page.getByRole("link", { name: /Open masked PDF/ }).getAttribute("href"));
  assert.equal(masked.headers()["content-type"], "application/pdf");
  assert.notDeepEqual(await masked.body(), pdf);
  await tab("Documents");
  const original = await page.request.get(await page.getByRole("link", { name: "Download original" }).getAttribute("href"));
  assert.deepEqual(await original.body(), pdf);
  await tab("History");
  await page.locator(".history-list").getByText("AI Analysis · Completed", { exact: true }).waitFor();
  console.log("PASS: real worker analysis, deadline, quoted evidence, masked PDF, original and history", externalId);

  const ask = async (question, expected) => {
    const answers = page.getByRole("log").locator(".exchange-answer");
    const next = answers.nth(await answers.count());
    await page.getByLabel("Question", { exact: true }).fill(question);
    await tab("Ask copilot");
    await next.waitFor({ timeout: 180000 });
    assert.match(await next.innerText(), expected);
    return next;
  };
  await tab("Copilot");
  const criteria = await ask(
    "A fax arrived requesting a lumbar spine MRI for a member with 3 weeks of low back pain. Does it meet the medical policy, and if not, what is missing?",
    /Documentation to verify: conservative care summary/i,
  );
  assert.doesNotMatch(await criteria.innerText(), /Patient information is unavailable|Submitted via:/i);
  assert.equal(await page.getByRole("log").locator(".citation-link").count(), 2);
  await ask("Which expedited requests are at risk of missing the 72-hour deadline, and why are they stuck?",
    /expedited cases (are )?due within 24 hours/i);
  await tab("What is this case about?");
  await tab("Ask copilot");
  assert.match(intake.case_number, /^PA-\d{7}$/);
  const summary = page.getByRole("log").locator(".exchange-answer").filter({ hasText: intake.case_number });
  await summary.waitFor({ timeout: 180000 });
  assert.match(await summary.innerText(), /SYN-SVC-001/);
  assert.doesNotMatch(await summary.innerText(), /SYN-REVIEW-01|provider-demo|expedited cases due within/i);
  await tab("Close Copilot");
  const history = await page.request.get("/api" + path + "/copilot");
  assert.deepEqual((await history.json()).turns.map(t => t.intent), ["case_info", "expedited_risk", "case_evidence"]);
  console.log("PASS: lumbar MRI missing document, expedited risk and recorded intents");

  // The synthetic case must still be undecided after analysis and copilot use.
  const read = async (suffix = "") => {
    const response = await page.request.get("/api" + path + suffix);
    assert.equal(response.status(), 200);
    return response.json();
  };
  const pending = await read();
  assert.equal(pending.ai_recommendation, "pend_for_review");
  assert.equal(pending.final_decision, null);
  assert.equal(pending.document_version, record.document_version);
  assert.equal(pending.history.some(item => item.event === "decision"), false);

  await page.getByLabel("Outcome", { exact: true }).selectOption("denied");
  await page.getByLabel("Reason", { exact: true }).fill(
    "Synthetic review of SYN-001. The required conservative care summary is missing."
  );
  await tab("Record decision");
  const [signed] = await Promise.all([
    page.waitForResponse(response => response.request().method() === "POST"
      && new URL(response.url()).pathname === "/api" + path + "/decisions"),
    tab("Confirm denial"),
  ]);
  assert.equal(signed.status(), 200);
  await page.locator(".history-list").getByText(/Decision · Denied/i).waitFor();
  assert.equal(await page.getByRole("button", { name: "Record decision" }).count(), 0);
  const closed = await read();
  assert.equal(closed.final_decision, "denied");
  assert.equal(closed.ai_recommendation, pending.ai_recommendation);
  assert.equal(closed.due_at, intake.due_at);
  assert.equal(closed.document_version, pending.document_version);
  const decisions = (await read("/audit")).events.filter(event => event.event === "decision");
  assert.deepEqual(decisions.map(event => [event.role, event.outcome]), [["physician", "denied"]]);
  console.log("PASS: pending recommendation, physician decision, unchanged deadline and one audit event");
} finally {
  await browser.close();
}
