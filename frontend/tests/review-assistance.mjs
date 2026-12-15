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
    const body = route.request().postDataJSON();
    assert.equal(body.previous, questions.at(-1));
    questions.push(body.question);
    return route.fulfill({ json: { mode: "agent", provider: body.previous ? "openai" : undefined, answer: "Review the clinical exam." } });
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
  await button("Copilot").click();
  await page.getByText("Case questions are available to clinical reviewers only.").waitFor();
  await button("Close Copilot").click();

  role = "nurse";
  await page.reload();
  await page.getByText("0 of 1 selected", { exact: true }).waitFor();
  await page.locator('input[name="suggestion"]').check();
  await page.getByText("1 of 1 selected", { exact: true }).waitFor();
  await button("Review criteria").click();
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  const question = page.getByLabel("Question", { exact: true });
  await button("Copilot").click();
  await button("Summarize the clinical evidence with source pages.").click();
  const warning = page.getByText("Synthetic demo only. Do not enter real patient data.", { exact: true });
  await warning.waitFor();
  assert.equal(await question.getAttribute("aria-describedby"), await warning.getAttribute("id"));
  assert.match(await question.inputValue(), /clinical evidence/);
  await button("Which criteria are not met or unclear, and what documentation is missing?").click();
  const edited = (await question.inputValue()) + " Include page references.";
  await question.fill(edited);
  await question.press("Escape");
  await question.waitFor({ state: "hidden" });
  await button("Copilot").click();
  assert.equal(await question.inputValue(), edited);
  assert.deepEqual(questions, []);
  await button("Ask copilot").click();
  await page.getByRole("log").getByText("Review the clinical exam.").waitFor();
  assert.deepEqual(questions, [edited]);
  assert.equal(await question.inputValue(), "");
  await page.getByRole("log").getByText("AI assisted", { exact: true }).waitFor();
  await question.fill("Why?");
  await button("Ask copilot").click();
  await page.getByRole("log").getByText("Why?", { exact: true }).waitFor();
  await page.getByRole("log").getByText("AI assisted · OpenAI", { exact: true }).waitFor();
  const timed = (id, hours) => ({ ...entry, id, urgency: "expedited",
    due_at: new Date(Date.now() + hours * 3600000).toISOString() });
  const cases = [entry, timed("later", 25), timed("soon", 4), timed("late", -2),
    { ...timed("closed", -5), status: "approved" }];
  await page.route("**/api/cases*", route => route.fulfill({ json: { cases } }));
  const requests = [];
  await page.route("**/api/copilot", route => {
    const body = route.request().postDataJSON();
    requests.push(body);
    if (body.question === "Access denied") return route.fulfill({ status: 403 });
    if (requests.length <= 2) return route.fulfill({ json: {
      mode: "agent", provider: body.previous ? "openai" : "ollama",
      answer: "Check the overdue request.", links: [{ id: "late", label: "Late case" }], context: "opaque-plan",
    } });
    return route.fulfill({ json: { mode: "fallback", answer: "", links: [], context: "" } });
  });
  await button("Close Copilot").click();
  await page.getByRole("link", { name: "Review queue", exact: true }).first().click();
  await button("Copilot").click();
  await warning.waitFor();
  for (const prompt of ["Where should I start?", "And the urgent ones?"]) {
    await question.fill(prompt);
    await button("Ask copilot").click();
    await page.getByRole("log").getByText(prompt, { exact: true }).waitFor();
  }
  assert.deepEqual(requests, [
    { scope: "queue", question: "Where should I start?" },
    { scope: "queue", question: "And the urgent ones?", previous: "opaque-plan" },
  ]);
  assert.deepEqual(await page.getByRole("log").getByText("AI assisted").allTextContents(),
    ["AI assisted · Ollama", "AI assisted · OpenAI"]);
  assert.equal(await page.getByRole("link", { name: "Late case" }).first().getAttribute("href"), "/cases/late");
  await question.fill("Access denied");
  await button("Ask copilot").click();
  await page.locator("#copilot-drawer").getByRole("alert").waitFor();
  assert.equal(await question.inputValue(), "Access denied");
  assert.equal(await page.locator(".exchange").count(), 2);
  for (const [prompt, ids] of [
    ["Which cases should I review first?", ["late", "soon", "later", "synthetic"]],
    ["Which cases are overdue?", ["late"]],
    ["Which expedited cases are at risk?", ["late", "soon"]],
    ["What is due in the next 24 hours?", ["soon"]],
  ]) {
    if (prompt.startsWith("Which")) await button(prompt).click();
    else await question.fill(prompt);
    await button("Ask copilot").click();
    await page.getByRole("log").getByText(prompt, { exact: true }).waitFor();
    const answer = page.locator(".exchange-answer").last();
    assert.deepEqual(await answer.getByRole("link").allTextContents(), ids, prompt);
    assert.ok((await answer.innerText()).startsWith(ids.length + " open"));
  }
  assert.equal(await page.getByRole("log").getByText("Rule-based fallback", { exact: true }).count(), 4);
  await page.getByRole("log").getByRole("link", { name: "synthetic" }).click();
  await page.getByRole("heading", { name: "Case · synthetic" }).waitFor();
  assert.equal(await page.getByRole("log").count(), 0);
  assert.deepEqual(questions, [edited, "Why?"]);
  console.log("PASS editable confidence filter, draft visibility, editable question suggestions and explicit submission");
} finally {
  await browser.close();
}
