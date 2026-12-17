import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(12000);
  const button = name => page.getByRole("button", { name, exact: true });
  const text = "A record (dated) must be present [A+B]. Red\nﬂags.";
  const criteria = Array.from({ length: 200 }, (_, index) => ({
    id: `C${index + 1}`, page: index + 1, text: index === 199 ? text : `Requirement ${index + 1}`,
    category: index === 199 ? "Unclassified" : "Coverage",
    any_of: [], required_documents: [], supporting_pages: [],
  }));
  const policy = {
    id: "training", filename: "sample.pdf", status: "draft", revision: 1, history: [], error_code: null,
    pages: criteria.map(item => item.text.replace("must be", "must\n  be")),
    definition: {
      source: "public", title: "Training", policy_id: "EX", plan_id: "DEMO", version: "1",
      effective_date: "2026-01-01", service_type: "Training", service_codes: ["A"], scope: "", limitations: "",
      criteria, review_summary: { pages_scanned: 200, candidate_count: 200, unclassified_count: 1,
        batch_count: 4, skipped_batches: 1 },
    },
  };
  const writes = [];
  const offline = new Set(["library", "policy"]);
  const outage = "Copilot is unavailable. Please try again.";
  const publishedLink = { id: "published", label: "Draft protocol updates" };
  const responses = new Map([
    ["Show published policies", { answer: "One published policy.", links: [publishedLink] }],
    ["Find policies for service code MRI-42", { answer: "One policy for MRI-42.", links: [publishedLink] }],
    ["List draft policies", { answer: "One draft.", links: [{ id: "training", label: "Training" }] }],
    ["What are the criteria?", { answer: "p. 1 · Requirement 1\np. 5 · Requirement 5\nSee remaining criteria." }],
    ["What does this policy cover?", { answer: "Plan: DEMO · Effective: 2026-01-01\nService codes: A" }],
    ["What limitations apply?", { answer: "No limitations recorded." }],
  ]);
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/copilot/stream") {
      const body = request.postDataJSON();
      const detail = page.url().endsWith("/training");
      assert.equal(body.scope, detail ? "policy" : "library");
      assert.equal(body.policy_id, detail ? "training" : undefined);
      assert.equal(body.timezone, undefined);
      const result = offline.delete(body.scope)
        ? { mode: "fallback", answer: outage, links: [], context: "" }
        : { mode: "agent", links: [], context: body.scope, ...responses.get(body.question) };
      return route.fulfill({ contentType: "text/event-stream",
        body: `event: result\ndata: ${JSON.stringify(result)}\n\nevent: done\ndata: {}\n\n` });
    }
    if (path === "/api/session") return route.fulfill({ json: { account: "systemadmin", capabilities: ["manage_policies"] } });
    if (path.endsWith("/pdf")) return route.fulfill({ status: 204 });
    if (request.method() !== "GET") {
      const body = request.postDataJSON();
      writes.push({ path, body });
      if (request.method() === "PUT") policy.definition = body.definition;
      if (path.endsWith("/publish")) policy.status = "published";
      policy.revision++;
    }
    return route.fulfill({ json: policy });
  });

  const published = { ...policy, id: "published", status: "published",
    definition: { ...policy.definition, title: "Draft protocol updates", service_codes: ["MRI-42"] } };
  await page.route("**/api/policies", route => route.fulfill({ json: { policies: [policy, published] } }));
  await page.goto(new URL("/policies", base).href);
  await button("Copilot").click();
  const latest = page.locator(".exchange-answer").last();
  async function submit(retry = false) {
    const prompt = await page.getByLabel("Question", { exact: true }).inputValue();
    await button("Ask copilot").click();
    if (retry) {
      await page.getByRole("alert").filter({ hasText: outage }).waitFor();
      assert.equal(await page.getByLabel("Question", { exact: true }).inputValue(), prompt);
      assert.equal(await page.locator(".exchange").count(), 0);
      await button("Ask copilot").click();
    }
    await page.getByRole("log").getByText(prompt, { exact: true }).waitFor();
  }
  await button("Show published policies").click();
  await submit(true);
  assert.deepEqual(await latest.getByRole("link").allTextContents(), ["Draft protocol updates"]);
  await page.getByLabel("Question", { exact: true }).fill("Find policies for service code MRI-42");
  await submit();
  assert.deepEqual(await latest.getByRole("link").allTextContents(), ["Draft protocol updates"]);
  await button("List draft policies").click();
  await submit();
  assert.deepEqual(await latest.getByRole("link").allTextContents(), ["Training"]);
  await page.getByRole("log").getByRole("link", { name: "Training" }).click();
  await button("What are the criteria?").click();
  await submit(true);
  await page.getByRole("log").getByText(/p. 1 · Requirement 1/).waitFor();
  assert.match(await latest.innerText(), /p. 5 · Requirement 5.*remaining criteria/s);
  await button("What does this policy cover?").click();
  await submit();
  assert.match(await latest.innerText(), /Plan: DEMO · Effective: 2026-01-01.*Service codes: A/s);
  await button("What limitations apply?").click();
  await submit();
  assert.match(await latest.innerText(), /No limitations recorded/);
  await button("Close Copilot").click();
  await page.getByText(/200 pages scanned/).waitFor();
  const serviceType = page.getByRole("combobox", { name: "Service type (optional)" });
  assert.equal(await serviceType.inputValue(), "Training");
  assert(await button("Publish").isDisabled());
  assert(await button("Save draft").isDisabled());
  assert.equal(await page.getByRole("article").count(), 10);
  for (let i = 1; i <= 10; i++) await button(`Add C${i}`).click();
  await button("Next").click();
  await button("Add C11").click();
  await button("Add C12").click();
  await button("Add C13").click();
  const alternatives = page.getByLabel(/Alternative conditions/);
  for (let i = 0; i < 4; i++) {
    await page.getByText("Supporting pages and alternatives", { exact: true }).nth(i).click();
    await alternatives.nth(i).fill("A\nB\nC\nD\nE");
  }
  await page.getByText("Analysis paths (29)", { exact: false }).waitFor();
  assert(await button("Save draft").isEnabled());
  await alternatives.first().fill("A\nB\nC\nD\nE\nF");
  assert(await button("Save draft").isDisabled());
  for (let i = 13; i >= 1; i--) await button(`Remove criterion ${i}`).click();

  await page.setViewportSize({ width: 375, height: 820 });
  await page.getByLabel("Category").selectOption({ label: "Unclassified (1)" });
  await page.getByLabel("Find excerpt").fill("red flags");
  await page.getByLabel("Find excerpt").press("Enter");
  assert.equal(await page.getByRole("article").count(), 1);
  await button("View page 200").click();
  assert.equal(await page.locator("mark").textContent(), policy.pages[199]);
  assert((await page.getByRole("link", { name: /Open PDF/ }).getAttribute("href")).endsWith("#page=200"));
  await button("Back to review").click();
  await button("Add C200").click();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.getByLabel("Criterion text").fill("Verified record");
  await page.getByLabel(/Required documents/).fill("Record");
  await page.locator("fieldset fieldset").getByRole("button", { name: "View page 200" }).click();
  await page.getByText(/No exact match/).waitFor();
  await button("Save draft").click();
  const confirmation = page.getByRole("checkbox", { name: /I checked the full PDF/ });
  await confirmation.waitFor();
  assert.deepEqual(writes, [{ path: "/api/policies/training", body: { revision: 1, definition: {
    source: "public", title: "Training", policy_id: "EX", plan_id: "DEMO", version: "1",
    effective_date: "2026-01-01", service_type: "Training", service_codes: ["A"], scope: "", limitations: "",
    criteria: [{ id: "C200", page: 200, text: "Verified record", required_documents: ["Record"],
      supporting_pages: [], any_of: [] }],
  } } }]);
  assert(await button("Publish").isDisabled());
  await confirmation.check();
  assert(await button("Publish").isEnabled());
  await serviceType.selectOption("Diagnostic Imaging");
  assert(await button("Publish").isDisabled());
  await button("Save draft").click();
  await confirmation.waitFor();
  assert.equal(writes.at(-1).body.definition.service_type, "Diagnostic Imaging");
  await confirmation.check();
  await page.getByLabel("Criterion text").fill("Changed");
  assert(await button("Publish").isDisabled());
  await serviceType.selectOption("");
  await button("Save draft").click();
  await confirmation.check();
  assert.equal(writes.at(-1).body.definition.service_type, "");
  await button("Publish").click();
  await page.getByText("Policy published").waitFor();
  await page.getByText("Not specified", { exact: true }).waitFor();
  assert.deepEqual(writes.at(-1), { path: "/api/policies/training/publish", body: { revision: 4, confirmed: true } });
  console.log("Policy review, page citation, limits and explicit publish confirmation passed.");
} finally {
  await browser.close();
}
