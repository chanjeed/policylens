import { mockAccounts } from "./mock-accounts.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(6000);
  const entry = { id: "PA-123", status: "ready", service_name: "Lumbar MRI", document_version: 1 };
  let role = "physician";
  let status = 200;
  let sessionOffline = false;
  const writes = [];
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() !== "GET") writes.push(path);
    if (path === "/api/session" && sessionOffline) return route.fulfill({ status: 503, json: {} });
    if (path === "/api/session") return route.fulfill({ json: {
      account: role, role, capabilities: role === "intake" ? ["intake"] : ["review_documents", "decide"],
    } });
    if (path === "/api/cases") return route.fulfill({ json: { cases: [entry] } });
    return route.fulfill({ status, json: status === 200 ? entry : {} });
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const open = page.getByRole("link", { name: entry.id });
  const reason = page.locator("#decision-reason");
  const outcome = page.locator("#outcome");
  const record = button("Record decision");
  let prompts = 0;
  page.on("dialog", async dialog => { prompts++; await dialog.dismiss(); });
  async function cancel(action) {
    const before = prompts;
    await action();
    assert.equal(prompts, before + 1);
  }
  await mockAccounts(page);
  await page.goto("/");
  await open.click();
  await page.locator(".deadline-warning").filter({ hasText: "missing or invalid decision deadline" }).waitFor();
  entry.due_at = new Date(Date.now() - 60000).toISOString();
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  await page.locator(".request-panel .error-panel").filter({ hasText: "decision deadline has passed" }).waitFor();
  assert.equal(await page.locator(".case-timing .deadline-risk").innerText(), "Overdue by 1 min");
  await outcome.selectOption("denied");
  await reason.fill("Synthetic draft");
  const reloadDialog = page.waitForEvent("dialog");
  await page.evaluate(() => location.reload());
  assert.equal((await reloadDialog).type(), "beforeunload");
  assert.equal(await reason.inputValue(), "Synthetic draft");
  await Promise.all([page.waitForEvent("dialog"), page.evaluate(() => history.back())]);
  assert.equal(await reason.inputValue(), "Synthetic draft");
  await cancel(() => page.locator(".back-link").click());
  await cancel(() => page.locator("header nav a").first().click());
  await cancel(() => page.getByRole("button", { name: "Sign out" }).click());
  assert.equal(await reason.inputValue(), "Synthetic draft");
  const refresh = () => page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  sessionOffline = true;
  await refresh();
  await button("Retry session").waitFor();
  assert(await reason.isHidden());
  sessionOffline = false;
  await button("Retry session").click();
  await reason.waitFor();
  assert.equal(await reason.inputValue(), "Synthetic draft");
  for (const version of [1, 2]) {
    await record.click();
    await button("Confirm denial").waitFor();
    assert(await button("Confirm denial").evaluate(node => node.classList.contains("danger")));
    status = 503;
    await refresh();
    await button("Retry loading case").waitFor({ timeout: 13000 });
    assert(await record.isDisabled());
    assert(await button("Confirm denial").isHidden());
    entry.document_version = version;
    status = 200;
    await button("Retry loading case").click();
    await page.getByText(/Could not refresh this case/).waitFor({ state: "hidden" });
    assert.equal(await reason.inputValue(), "Synthetic draft");
    assert.equal(await outcome.inputValue(), "denied");
    if (version === 2) {
      assert(await record.isDisabled());
      await button("I reviewed version 2").click();
    }
    assert(await record.isEnabled());
  }
  status = 403;
  await refresh();
  await page.getByText(/Could not load this case/).waitFor({ timeout: 13000 });
  assert.equal(await reason.count(), 0);
  role = "intake";
  status = 200;
  await page.goto("/");
  await button("New intake").click();
  const provider = page.locator("#provider-id");
  await provider.fill("synthetic");
  await cancel(() => open.click());
  await cancel(() => page.locator('td[data-field="service"]').click());
  assert.equal(await provider.inputValue(), "synthetic");
  assert.deepEqual(writes, []);
  console.log("PASS draft protection, transient failures, version change, access loss and intake navigation");
} finally {
  await browser.close();
}
