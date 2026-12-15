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
    if (path === "/api/copilot") {
      assert.equal(route.request().postDataJSON().scope, page.url().endsWith("/operations") ? "operations" : "library");
      return route.fulfill({ json: { mode: "fallback", answer: "", links: [], context: "" } });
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
  await page.getByRole("log").getByText("Rule-based fallback").waitFor();
  await operations.click();
  await button("What is the current backlog?").click();
  await button("Ask copilot").click();
  await page.getByRole("log").getByText(/Overdue: 1 · Due within 24 hours: 2 · Needs review: 4.*3 queued/s).waitFor();
  await button("How is analysis volume trending?").click();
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
