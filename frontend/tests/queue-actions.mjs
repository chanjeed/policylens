import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const cases = Array.from({ length: 30 }, (_, i) => ({
  id: `MRI-${100 + i}`, status: i ? "needs_review" : "analyzing", urgency: "expedited",
  reason: i ? "Clinical review required" : "Processing",
  due_at: new Date(Date.now() + i * 60000).toISOString(),
}));

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(10000);
  let role = "nurse";
  let failPath = "/api/cases";
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === failPath) return route.fulfill({ status: 503, json: {} });
    if (request.url().endsWith("?assignment=mine")) return route.fulfill({ json: { cases: [] } });
    if (path === "/api/session") {
      if (request.method() === "POST") role = request.postDataJSON().account;
      const capabilities = role === "physician" ? ["review_documents", "decide"] : role === "nurse" ? ["review_documents"] : [];
      return route.fulfill({ json: { account: role, role, capabilities } });
    }
    if (path === "/api/cases") return route.fulfill({ json: { cases } });
    return route.fulfill({ json: cases.find(item => path === `/api/cases/${item.id}`) ?? {} });
  });
  await page.goto("/");
  await page.getByText(/Could not load the queue/).waitFor();
  failPath = "";
  await page.getByRole("button", { name: "Retry queue" }).click();
  const available = page.getByRole("button", { name: "Available to review" });
  const search = page.getByPlaceholder("Find a case or service");
  const sort = page.getByRole("columnheader", { name: "Decision deadline" });
  const last = page.getByRole("link", { name: "Review criteria" }).last();
  await page.getByText("Processing", { exact: true }).waitFor();
  await page.getByText(/Last updated/).waitFor();
  await page.keyboard.press("/");
  assert(await search.evaluate(input => input === document.activeElement));
  await search.fill("MRI");
  await search.press("/");
  assert.equal(await search.inputValue(), "MRI/");
  await search.press("Escape");
  assert.equal(await search.inputValue(), "");
  const help = page.getByText("Queue help", { exact: true });
  await help.click();
  const shortcut = page.getByRole("checkbox", { name: /focus search/ });
  await shortcut.uncheck();
  await help.focus();
  await page.keyboard.press("/");
  assert(await help.evaluate(summary => summary === document.activeElement));
  await help.click();
  for (const width of [375, 1024, 1280]) {
    await page.setViewportSize({ width, height: 720 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), String(width));
  }
  const overdue = page.getByRole("button", { name: /^Overdue/ });
  const upcoming = page.getByRole("button", { name: /^Due within 24h/ });
  await overdue.click();
  assert.equal(await page.locator("tbody tr").count(), 1);
  await upcoming.click();
  assert.equal(await page.locator("tbody tr").count(), 29);
  await upcoming.click();
  const status = page.getByRole("combobox", { name: "Status", exact: true });
  await status.selectOption("needs_review");
  await page.getByRole("combobox", { name: "Assignment" }).selectOption("mine");
  await page.getByText(/No cases match/).waitFor();
  assert.equal(await status.inputValue(), "needs_review");
  await page.getByRole("button", { name: "Clear filters" }).click();
  await available.click();
  assert.equal(await page.locator("tbody tr").count(), 29);
  await search.fill("MRI");
  await sort.getByRole("button").click();
  await search.fill("no-such-case");
  await page.getByText(/No cases match/).waitFor();
  await search.fill("MRI");
  assert.equal(await sort.getAttribute("aria-sort"), "ascending");
  await last.scrollIntoViewIfNeeded();
  const offset = await page.evaluate(() => scrollY);
  assert(offset > 0);
  await last.click();
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  await page.getByText("Case 29 of 29").waitFor();
  const next = page.getByRole("link", { name: "Next case" });
  assert.equal(await next.count(), 0);
  failPath = "/api/cases/MRI-128";
  await page.getByRole("link", { name: "Previous case" }).click();
  await page.getByText(/Could not load this case/).waitFor();
  failPath = "";
  await page.getByRole("button", { name: "Retry loading case" }).click();
  await page.getByRole("heading", { name: "MRI-128" }).waitFor();
  await next.click();
  await page.getByRole("heading", { name: "MRI-129" }).waitFor();
  await page.getByRole("navigation").getByRole("link", { name: "Review queue" }).click();
  await page.waitForFunction(y => Math.abs(scrollY - y) < 5, offset);
  assert.equal(await available.getAttribute("aria-pressed"), "true");
  assert.equal(await search.inputValue(), "MRI");
  await help.click();
  assert.equal(await shortcut.isChecked(), false);
  await shortcut.check();
  await help.click();
  await page.keyboard.press("/");
  assert(await search.evaluate(input => input === document.activeElement));
  assert.equal(await sort.getAttribute("aria-sort"), "ascending");
  await page.getByLabel("Demo account").selectOption("provider");
  await page.getByRole("button", { name: "Provider inbox" }).waitFor();
  assert.equal(await search.inputValue(), "");
  assert.equal(await available.count(), 0);
  assert.equal(await last.count(), 0);
  await page.getByLabel("Demo account").selectOption("physician");
  await last.click();
  const reason = page.getByLabel("Reason", { exact: true });
  await reason.fill("Synthetic draft");
  page.once("dialog", dialog => dialog.dismiss());
  await page.getByRole("link", { name: "Previous case" }).click();
  assert.equal(await reason.inputValue(), "Synthetic draft");
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("link", { name: "Previous case" }).click();
  await page.getByRole("heading", { name: "MRI-128" }).waitFor();
  assert.equal(await reason.inputValue(), "");
  console.log("PASS queue actions, return position, search, sorting and account isolation");
} finally {
  await browser.close();
}
