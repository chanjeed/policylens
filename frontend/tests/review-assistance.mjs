import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 375, height: 812 } });
  page.setDefaultTimeout(10000);
  const questions = [];
  const entry = {
    id: "synthetic", status: "needs_review", urgency: "standard", document_version: 1,
    received_at: new Date().toISOString(), due_at: new Date(Date.now() + 7 * 86400000).toISOString(),
    fields: {
      service_code: { value: "SYN-001", confidence: 0.79 },
      urgency: { value: "standard", confidence: 0.8 },
    },
    criteria: [{ criterion_id: "C1", status: "unclear", description: "Clinical exam" }],
    information_request_suggestions: [
      { kind: "clinical", label: "Exam report", message: "Please provide the exam report.", requires_pdf: true },
      { kind: "internal", label: "Internal review", message: "Review locally." },
    ],
  };
  let role = "intake";
  await page.route("**/api/session", route => route.fulfill({
    json: { role, account: role, capabilities: role === "intake" ? [] : ["review_documents", "copilot"] },
  }));
  await page.route("**/api/cases/synthetic", route => route.fulfill({ json: entry }));
  await page.route("**/api/cases/synthetic/copilot", route => {
    questions.push(route.request().postDataJSON().question);
    return route.fulfill({ json: { answer: "Review the clinical exam." } });
  });
  const button = name => page.getByRole("button", { name, exact: true });
  await page.goto("/cases/synthetic");
  const filter = button("Low confidence (1)");
  await filter.click();
  assert.equal(await button("Edit Urgency").count(), 0);
  await button("Edit Service code").click();
  await page.getByLabel("Service code", { exact: true }).fill("SYN-002");
  await button("All editable (6)").click();
  assert.equal(await page.getByLabel("Service code", { exact: true }).inputValue(), "SYN-002");
  assert(await filter.isDisabled());
  await button("Discard changes").click();
  await button("Edit Urgency").waitFor();
  assert.equal(await button("Ask copilot").count(), 0);

  role = "nurse";
  await page.reload();
  await page.getByText("0 of 1 selected", { exact: true }).waitFor();
  await page.locator('input[name="suggestion"]').check();
  await page.getByText("1 of 1 selected", { exact: true }).waitFor();
  await button("Review criteria").click();
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  const question = page.getByLabel("Question", { exact: true });
  await button("Summarize the clinical evidence with source pages.").click();
  assert.match(await question.inputValue(), /clinical evidence/);
  await button("Which criteria are not met or unclear, and what documentation is missing?").click();
  const edited = (await question.inputValue()) + " Include page references.";
  await question.fill(edited);
  assert.deepEqual(questions, []);
  await button("Ask copilot").click();
  await page.getByRole("log").getByText("Review the clinical exam.").waitFor();
  assert.deepEqual(questions, [edited]);
  assert.equal(await question.inputValue(), "");
  console.log("PASS editable confidence filter, draft visibility, editable question suggestions and explicit submission");
} finally {
  await browser.close();
}
