import assert from "node:assert/strict";
import { queuePage } from "./mock-queue.mjs";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const timezone = "Asia/Tokyo";
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 375, height: 812 }, timezoneId: timezone });
  page.setDefaultTimeout(10000);
  await page.route("**/api/**", route => route.fulfill({ status: 404 }));
  const questions = [];
  const outage = "Copilot is unavailable. Please try again.";
  const localNotice = "OpenAI unavailable. Copilot used local Ollama.";
  let caseOffline = true;
  const entry = {
    local_fallback: true,
    id: "synthetic", status: "needs_review", urgency: "standard", document_version: 1,
    received_at: new Date().toISOString(), due_at: new Date(Date.now() + 7 * 86400000).toISOString(),
    fields: {
      service_code: { value: "SYN-001", confidence: 0.79, needs_review: true },
      urgency: { value: "standard", confidence: 0.9 },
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
  const mockCopilot = (path, handler) => page.route(new RegExp(path + "(/stream)?$"), route => handler({
    request: () => route.request(),
    fulfill: options => options.json && route.request().url().endsWith("/stream")
      ? route.fulfill({ contentType: "text/event-stream",
          body: `event: result\ndata: ${JSON.stringify(options.json)}\n\nevent: done\ndata: {}\n\n` })
      : route.fulfill(options),
  }));
  await mockCopilot("/api/cases/synthetic/copilot", route => {
    const body = route.request().postDataJSON();
    assert.equal(body.previous, questions.at(-1));
    assert.equal(body.document_version, entry.document_version);
    if (body.previous && caseOffline) {
      caseOffline = false;
      return route.fulfill({ json: { mode: "fallback", answer: outage, citations: [] } });
    }
    questions.push(body.question);
    if (body.question === "Try locally") {
      return route.fulfill({ json: { mode: "agent", provider: "ollama", fallback_reason: "http_401", answer: "Check the report." } });
    }
    return route.fulfill({ json: { mode: "agent", provider: body.previous ? "openai" : undefined, answer: "Review the clinical exam." } });
  });
  const button = name => page.getByRole("button", { name, exact: true });
  await page.goto("/cases/synthetic");
  const filter = button("Low confidence (1)");
  await filter.click();
  assert.equal(await page.getByText("Local analysis requires review.").count(), 0);
  assert.equal(await button("Edit Urgency").count(), 0);
  await button("Edit Service code").click();
  await page.getByLabel("Service code", { exact: true }).fill("SYN-002");
  await button("All editable (7)").click();
  assert.equal(await page.getByLabel("Service code", { exact: true }).inputValue(), "SYN-002");
  assert(await filter.isDisabled());
  await button("Discard changes").click();
  await page.route("**/api/cases/synthetic/intake-fields", route => {
    assert.equal(route.request().method(), "PATCH");
    assert.deepEqual(route.request().postDataJSON(), { plan_id: "DEMO-HEALTH" });
    entry.fields.plan_id = { value: "DEMO-HEALTH", confidence: 1 };
    entry.document_version++;
    return route.fulfill({ json: entry });
  });
  await button("Edit Plan ID").click();
  const plan = page.getByLabel("Plan ID", { exact: true });
  assert.equal(await plan.inputValue(), "");
  await plan.fill(" DEMO-HEALTH ");
  await button("Save changes").click();
  await page.getByText("Intake correction recorded.").waitFor();
  await page.reload();
  await button("Edit Plan ID").click();
  assert.equal(await plan.inputValue(), "DEMO-HEALTH");
  assert(await button("Save changes").isDisabled());
  await button("Cancel Plan ID").click();
  entry.fields.plan_id = { value: "DEMO-HEALTH", confidence: 0.75, needs_review: true };
  await page.reload();
  await button("Edit Plan ID").click();
  assert.equal(await plan.inputValue(), "DEMO-HEALTH");
  assert(await button("Save changes").isEnabled());
  await button("Save changes").click();
  await page.getByText("Intake correction recorded.").waitFor();
  await button("Edit Urgency").waitFor();
  assert.equal(await button("Ask copilot").count(), 0);
  await button("Copilot").click();
  await page.getByText("Case questions are available to clinical reviewers only.").waitFor();
  await button("Close Copilot").click();

  entry.urgency_review = "not_detected";
  entry.fields.urgency = { value: null, confidence: null, needs_review: true };
  await page.reload();
  await page.getByText("Not detected", { exact: true }).first().waitFor();
  assert.equal(await page.getByText("Standard", { exact: true }).count(), 0);
  entry.urgency_review = "possible_expedited";
  entry.fields.urgency = { value: null, confidence: 0.83, needs_review: true };
  await page.reload();
  await button("Low confidence (2)").click();
  await page.getByText(/Possible expedited request/).waitFor();
  await button("Edit Urgency").click();
  const urgency = page.getByLabel("Urgency", { exact: true });
  assert.equal(await urgency.inputValue(), "");
  assert(await button("Save changes").isDisabled());
  await urgency.selectOption("standard");
  assert(await button("Save changes").isEnabled());
  await urgency.selectOption("expedited");
  assert(await button("Save changes").isEnabled());
  role = "nurse";
  await page.reload();
  await page.getByText("Local analysis requires review.").waitFor();
  await page.getByText("0 of 1 selected", { exact: true }).waitFor();
  await page.locator('input[name="suggestion"]').check();
  await page.getByText("1 of 1 selected", { exact: true }).waitFor();
  await button("Review criteria").click();
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  const question = page.getByLabel("Question", { exact: true });
  await button("Copilot").click();
  await button("Summarize the clinical evidence with source pages.").click();
  assert(await question.evaluate(node => node === document.activeElement));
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
  await page.getByRole("alert").filter({ hasText: outage }).waitFor();
  assert.equal(await question.inputValue(), "Why?");
  assert.equal(await page.locator(".exchange").count(), 1);
  await button("Ask copilot").click();
  await page.getByRole("log").getByText("Why?", { exact: true }).waitFor();
  await page.getByRole("log").getByText("AI assisted · OpenAI", { exact: true }).waitFor();
  await question.fill("Try locally");
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(localNotice).waitFor();
  const timed = (id, hours) => ({ ...entry, id, urgency: "expedited", urgency_review: undefined,
    due_at: new Date(Date.now() + hours * 3600000).toISOString() });
  const cases = [entry, timed("later", 25), timed("soon", 4), timed("late", -2),
    { ...timed("closed", -5), status: "approved" }];
  const queueReads = [];
  await page.route("**/api/cases*", route => {
    const params = new URL(route.request().url()).searchParams;
    queueReads.push(params);
    return route.fulfill({ json: queuePage(route.request(), params.get("inbox") === "true" ? [] : cases) });
  });
  const examples = [
    ["Which cases should I review first?", ["late", "soon", "later", "synthetic"]],
    ["Which cases are overdue?", ["late"]],
    ["Which expedited cases are at risk?", ["late", "soon"]],
    ["What is due in the next 24 hours?", ["soon"]],
  ];
  const sixDays = "Which cases have 6d left before deadline?";
  const longLabel = "Case 100 · Lumbar MRI · Standard · Needs review · 6d 1h left · Due 2026-12-21 12:00 JST";
  const grouped = "Count cases by status";
  const followUp = "Only expedited ones";
  const requests = [];
  let queueOffline = true;
  await mockCopilot("/api/copilot", route => {
    const body = route.request().postDataJSON();
    requests.push(body);
    if (body.question === "Access denied") return route.fulfill({ status: 403 });
    if (body.question === "Try locally") return route.fulfill({ json: {
      mode: "agent", provider: "ollama", fallback_reason: "http_429",
      answer: "Check the overdue request.", links: [], context: "opaque-plan",
    } });
    if (requests.length <= 2) return route.fulfill({ json: {
      mode: "agent", provider: body.previous ? "openai" : "ollama",
      answer: "Check the overdue request.", links: [{ id: "late", label: "Late case" }], context: "opaque-plan",
    } });
    function reply(answer, links, context, more = false, mode = "agent") {
      return route.fulfill({ json: { mode, answer, links, context, more } });
    }
    if (body.question === sixDays) return reply("2 cases have six days left. Showing 1 of 2.",
      [{ id: "server-only", label: longLabel }], "page-one", true);
    if (body.next_page) return reply("Showing 2 of 2.", [{ id: "second", label: "Case 101" }], "page-two", false, "page");
    if (body.question === followUp && queueOffline) {
      queueOffline = false;
      return reply(outage, [], "", false, "fallback");
    }
    if (body.question === followUp) return reply("No expedited cases have six days left.", [], "expedited");
    if (body.question === "How many?") return reply("0 matching cases.", [], "count");
    if (body.question === grouped) return reply("Needs review · 4\nApproved · 1", [], "grouped");
    if (body.question === "Next page") return reply("Search expired. Start again.", [], "", false, "clarify");
    const ids = examples.find(([prompt]) => prompt === body.question)?.[1];
    if (ids) return reply(ids.length + " open", ids.map(id => ({ id, label: id })), "queue-plan");
    return reply("", [], "", false, "fallback");
  });
  await button("Close Copilot").click();
  await page.getByRole("link", { name: "Review queue", exact: true }).first().click();
  await button("Filters (0)").click();
  const urgencyFilter = page.getByRole("combobox", { name: "Urgency", exact: true });
  await urgencyFilter.selectOption("unverified");
  await page.getByText("1 of 5 cases", { exact: true }).waitFor();
  await page.getByText("Possible expedited", { exact: true }).first().waitFor();
  await urgencyFilter.selectOption("standard");
  await page.getByText(/No cases match/).waitFor();
  assert.equal(await page.getByText("Possible expedited", { exact: true }).count(), 0);
  await urgencyFilter.selectOption("all");
  await button("Done").click();
  const drafts = page.getByRole("navigation", { name: "Workbench" }).getByRole("link", { name: "Request drafts" });
  await drafts.click();
  await page.getByRole("heading", { name: "Request drafts" }).waitFor();
  assert.equal(await drafts.getAttribute("aria-current"), "page");
  await page.getByText("No requests in this queue yet.").waitFor();
  const readsBeforeChat = queueReads.length;
  await button("Copilot").click();
  await warning.waitFor();
  await page.getByText(/all cases you can access, regardless of table filters/).waitFor();
  assert.equal(await button(followUp).count(), 0);
  for (const prompt of ["Where should I start?", "And the urgent ones?"]) {
    await question.fill(prompt);
    await button("Ask copilot").click();
    await page.getByRole("log").getByText(prompt, { exact: true }).waitFor();
  }
  assert.deepEqual(requests, [
    { scope: "queue", question: "Where should I start?", timezone },
    { scope: "queue", question: "And the urgent ones?", timezone, previous: "opaque-plan" },
  ]);
  assert.deepEqual(await page.getByRole("log").getByText("AI assisted").allTextContents(),
    ["AI assisted · Ollama", "AI assisted · OpenAI"]);
  assert.equal(await page.getByRole("log").getByText(localNotice).count(), 0);
  assert.equal(await page.getByRole("link", { name: "Late case" }).first().getAttribute("href"), "/cases/late");
  await question.fill("Access denied");
  await button("Ask copilot").click();
  await page.locator("#copilot-drawer").getByRole("alert").waitFor();
  assert.equal(await question.inputValue(), "Access denied");
  assert.equal(await page.locator(".exchange").count(), 2);
  await question.fill("Show overdue cases");
  await button("Ask copilot").click();
  await page.getByRole("alert").filter({ hasText: /couldn’t verify/ }).waitFor();
  assert.equal(await question.inputValue(), "Show overdue cases");
  assert.equal(await page.locator(".exchange").count(), 2);
  await button("What is due in the next 24 hours?").click();
  assert(await question.evaluate(node => node === document.activeElement));
  await question.fill(sixDays);
  assert.equal(await question.inputValue(), sixDays);
  assert.equal(requests.length, 4);
  await button("Ask copilot").click();
  const log = page.getByRole("log");
  const serverLink = log.getByRole("link", { name: longLabel, exact: true });
  assert.equal(await serverLink.getAttribute("href"), "/cases/server-only");
  assert.ok(await page.locator("#copilot-drawer").evaluate(drawer => drawer.scrollWidth <= drawer.clientWidth));
  assert.equal(requests.at(-1).previous, "opaque-plan");
  await question.fill("Draft question");
  const nextResult = page.locator("#copilot-drawer").getByRole("button", { name: "Next page", exact: true });
  await nextResult.click();
  await log.getByText("Showing 2 of 2.").waitFor();
  assert.deepEqual(requests.at(-1), { scope: "queue", question: "Next page", next_page: true, timezone, previous: "page-one" });
  await log.getByText("Results", { exact: true }).waitFor();
  assert.equal(await nextResult.count(), 0);
  assert.equal(await question.inputValue(), "Draft question");
  await button(followUp).click();
  assert.equal(requests.length, 6);
  await button("Ask copilot").click();
  await page.getByRole("alert").filter({ hasText: outage }).waitFor();
  assert.equal(await question.inputValue(), followUp);
  assert.equal(await log.getByText(followUp).count(), 0);
  await button("Ask copilot").click();
  await log.getByText("No expedited cases have six days left.").waitFor();
  assert.deepEqual(requests.at(-1), requests.at(-2));
  assert.equal(requests.at(-1).previous, "page-two");
  await button("How many?").click();
  await button("Ask copilot").click();
  await log.getByText("0 matching cases.").waitFor();
  assert.equal(requests.at(-1).previous, "expedited");
  assert.ok(queueReads.slice(readsBeforeChat).every(params => params.get("inbox") === "true"));
  await button("New conversation").click();
  assert.equal(await page.locator(".exchange").count(), 0);
  assert.equal(await button(followUp).count(), 0);
  await button(grouped).click();
  await button("Ask copilot").click();
  await log.getByText(/Needs review · 4.*Approved · 1/s).waitFor();
  assert.deepEqual(requests.at(-1), { scope: "queue", question: grouped, timezone });
  assert.equal(await log.getByRole("link").count(), 0);
  await question.fill("Next page");
  await button("Ask copilot").click();
  await log.getByText("Clarification", { exact: true }).waitFor();
  await log.getByText("Search expired. Start again.").waitFor();
  assert.deepEqual(requests.at(-1), { scope: "queue", question: "Next page", timezone, previous: "grouped" });
  assert.equal(await button(followUp).count(), 0);
  await button("New conversation").click();
  for (const [prompt, ids] of examples) {
    await button(prompt).click();
    await button("Ask copilot").click();
    await page.getByRole("log").getByText(prompt, { exact: true }).waitFor();
    const answer = page.locator(".exchange-answer").last();
    assert.deepEqual(await answer.getByRole("link").allTextContents(), ids, prompt);
    assert.ok((await answer.innerText()).startsWith(ids.length + " open"));
  }
  assert.equal(await log.getByText("AI assisted", { exact: true }).count(), 4);
  await question.fill("Try locally");
  await button("Ask copilot").click();
  await log.getByText(localNotice).waitFor();
  await page.getByRole("log").getByRole("link", { name: "synthetic" }).click();
  await page.getByRole("heading", { name: "Case Copilot", exact: true }).waitFor();
  assert.equal(await page.getByRole("log").count(), 0);
  assert.deepEqual(questions, [edited, "Why?", "Try locally"]);
  console.log("PASS review assistance, queue answers, timezone, pagination, follow-ups, reset and explicit submission");
} finally {
  await browser.close();
}
