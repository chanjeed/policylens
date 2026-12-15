// Run against a local Next.js server. All API traffic uses synthetic responses.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(15000);
  let account = "systemadmin";
  let unavailable = false;
  let copilotOffline = true;
  const outage = "Copilot is unavailable. Please try again.";
  const responses = new Map([
    ["Show published policies", "No matches. Try a different policy."],
    ["What is the current backlog?", "Overdue: 1 · Due within 24 hours: 2 · Needs review: 4\nAnalysis jobs: 3 queued"],
    ["How is analysis volume trending?", "9 analyses completed. The latest 12 hours accounted for 7, compared with 2."],
  ]);
  let unauthorizedRequests = 0;
  const snapshot = {
    generated_at: "2026-12-14T01:00:00Z", worker: "stalled", ollama: "unreachable",
    cases_24h: 3, success_rate: null, avg_analysis_seconds: null,
    jobs: { queued: 3, running: 0, failed: 0, completed: 0 },
    overdue: 1, due_24h: 2, needs_review: 4, trend: [2, ...Array(22).fill(0), 7],
    errors: [{ at: "2026-12-14T00:45:00Z", action: "model_call", code: "model_call_failed", outcome: "failed" }],
  };
  await page.route("**/api/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/operations/usage") {
      const days = Number(new URL(route.request().url()).searchParams.get("days"));
      const current = { inputs: 100 * days, outputs: 21, cached: 4, measured: 1, records: 1, priced: 1, cost: 12000000 };
      return route.fulfill({ json: { current, previous: current, buckets: [current], per_job: null } });
    }
    if (path === "/api/copilot/stream") {
      const respond = result => route.fulfill({
        contentType: "text/event-stream",
        body: `event: result\ndata: ${JSON.stringify(result)}\n\nevent: done\ndata: {}\n\n`,
      });
      const body = route.request().postDataJSON();
      assert.equal(body.scope, page.url().endsWith("/operations") ? "operations" : "library");
      assert.equal(body.timezone, undefined);
      if (body.question === "How is analysis volume trending?") {
        assert.equal(body.previous, "operations-plan");
        if (copilotOffline) {
          copilotOffline = false;
          return respond({ mode: "fallback", answer: outage, links: [], context: "" });
        }
      }
      return respond({ mode: "agent", answer: responses.get(body.question), links: [], context: body.scope + "-plan" });
    }
    if (path === "/api/session") return route.fulfill({ json: {
      account, role: account, capabilities: account === "systemadmin" ? ["manage_policies"] : [],
    } });
    if (path === "/api/policies") return route.fulfill({ json: { policies: [] } });
    if (path === "/api/cases") return route.fulfill({ json: { cases: [] } });
    assert.equal(path, "/api/operations");
    if (account !== "systemadmin") unauthorizedRequests++;
    return unavailable ? route.fulfill({ status: 503 }) : route.fulfill({ json: snapshot });
  });
  await page.goto("/policies");
  const nav = page.getByRole("navigation", { name: "Workbench" });
  const policies = nav.getByRole("link", { name: "Policy library" });
  const operations = nav.getByRole("link", { name: "Operations" });
  assert.equal(await policies.getAttribute("aria-current"), "page");
  const button = name => page.getByRole("button", { name, exact: true });
  await button("Copilot").click();
  await button("Show published policies").click();
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/No matches/).waitFor();
  await page.getByRole("log").getByText("AI assisted").waitFor();
  await operations.click();
  await page.locator("#copilot-drawer").waitFor({ state: "hidden" });
  await page.getByText("121", { exact: true }).first().waitFor();
  await page.getByLabel("AI usage period").selectOption("7");
  await page.getByText("721", { exact: true }).first().waitFor();
  await page.getByLabel("AI usage period").selectOption("30");
  await page.getByText("3,021", { exact: true }).first().waitFor();
  await button("Copilot").click();
  await button("What is the current backlog?").click();
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/Overdue: 1 · Due within 24 hours: 2 · Needs review: 4.*3 queued/s).waitFor();
  await button("How is analysis volume trending?").click();
  await button("Ask copilot").click();
  await page.getByRole("alert").filter({ hasText: outage }).waitFor();
  assert.equal(await page.getByLabel("Question", { exact: true }).inputValue(), "How is analysis volume trending?");
  assert.equal(await page.locator(".exchange").count(), 1);
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/9 analyses completed.*latest 12 hours accounted for 7, compared with 2/).waitFor();
  await button("Close Copilot").click();
  await page.getByText("Stalled", { exact: true }).waitFor();
  await page.getByText("Unreachable", { exact: true }).waitFor();
  await page.getByText("model_call_failed").waitFor();
  assert.equal(await page.getByText("—", { exact: true }).count(), 2);
  assert.equal(await page.getByRole("link", { name: "Open Phoenix" }).getAttribute("href"),
    `http://127.0.0.1:${process.env.POLICYLENS_PHOENIX_PORT || 6006}/`);
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  const refresh = page.getByRole("button", { name: "Refresh", exact: true });
  unavailable = true;
  await refresh.click();
  await page.getByRole("alert").filter({ hasText: "Live status unavailable" }).waitFor();
  assert.equal(await page.getByText("Online", { exact: true }).count(), 0);
  Object.assign(snapshot, { worker: "active", ollama: "online", errors: [], success_rate: 100, avg_analysis_seconds: 9.1 });
  unavailable = false;
  await refresh.click();
  await page.getByText("No recent errors.").waitFor();
  await page.getByText("100%", { exact: true }).waitFor();
  await page.getByText("9.1s", { exact: true }).waitFor();
  assert.equal(await operations.getAttribute("aria-current"), "page");
  await policies.click();
  await page.getByRole("heading", { name: "Policy library", exact: true }).waitFor();
  assert.equal(await policies.getAttribute("aria-current"), "page");
  await operations.click();
  await page.getByRole("heading", { name: "Operations dashboard" }).waitFor();
  account = "nurse";
  await page.goto("/operations");
  await page.getByRole("heading", { name: "Review queue", exact: true }).waitFor();
  assert.equal(unauthorizedRequests, 0);
  assert.equal(await operations.count(), 0);
} finally {
  await browser.close();
}
