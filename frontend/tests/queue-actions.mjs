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
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/session") {
      if (request.method() === "POST") role = request.postDataJSON().account;
      return route.fulfill({ json: { account: role, role, capabilities: role === "nurse" ? ["review_documents"] : [] } });
    }
    if (path === "/api/cases") return route.fulfill({ json: { cases } });
    return route.fulfill({ json: cases.find(item => path === `/api/cases/${item.id}`) ?? {} });
  });
  await page.goto("/");
  const available = page.getByRole("button", { name: "Available to review" });
  const search = page.getByPlaceholder("Find a case or service");
  const sort = page.getByRole("columnheader", { name: "Decision deadline" });
  const last = page.getByRole("link", { name: "Review criteria" }).last();
  await page.getByText("Processing", { exact: true }).waitFor();
  await available.click();
  assert.equal(await page.locator("tbody tr").count(), 29);
  await search.fill("MRI");
  await sort.getByRole("button").click();
  await last.scrollIntoViewIfNeeded();
  const offset = await page.evaluate(() => scrollY);
  assert(offset > 0);
  await last.click();
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  await page.getByRole("navigation").getByRole("link", { name: "Review queue" }).click();
  await page.waitForFunction(y => Math.abs(scrollY - y) < 5, offset);
  assert.equal(await available.getAttribute("aria-pressed"), "true");
  assert.equal(await search.inputValue(), "MRI");
  assert.equal(await sort.getAttribute("aria-sort"), "ascending");
  await page.getByLabel("Demo account").selectOption("provider");
  await page.getByRole("button", { name: "Provider inbox" }).waitFor();
  assert.equal(await search.inputValue(), "");
  assert.equal(await available.count(), 0);
  assert.equal(await last.count(), 0);
  console.log("PASS queue actions, return position, search, sorting and account isolation");
} finally {
  await browser.close();
}
