import { mockAccounts, switchMockAccount } from "./mock-accounts.mjs";
import { queuePage } from "./mock-queue.mjs";
import { checkContrast } from "./check-contrast.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const cases = Array.from({ length: 30 }, (_, i) => ({
  id: `MRI-${100 + i}`, status: i ? "needs_review" : "analyzing", urgency: "expedited",
  case_number: `PA-${String(1042 + i).padStart(7, "0")}`,
  external_id: i ? `EXT-${100 + i}` : null,
  reason: i ? "Clinical review required" : "Processing",
  due_at: new Date(Date.now() + i * 30 * 60000).toISOString(),
}));

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, timezoneId: "Asia/Tokyo" });
  const errors = [];
  page.on("pageerror", error => errors.push(error.name));
  page.on("console", message => {
    // The signed-out session probe returns 401 while switching mock accounts.
    if (message.location().url === new URL("/api/session", base).href &&
        message.text().startsWith("Failed to load resource: the server responded with a status of 401")) return;
    if (message.type() === "error" && !message.text().startsWith("Failed to load resource: the server responded with a status of 503")) {
      errors.push(message.text());
    }
  });
  page.setDefaultTimeout(10000);
  let role = "nurse";
  let failPath = "/api/cases";
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === failPath) return route.fulfill({ status: 503, json: {} });
    if (path === "/api/session") {
      if (request.method() === "POST") role = request.postDataJSON().username;
      const capabilities = role === "physician" ? ["review_documents", "decide"] : role === "nurse" ? ["review_documents"] : [];
      return route.fulfill({ json: { account: role, role, capabilities } });
    }
    if (path === "/api/cases") {
      const mine = new URL(request.url()).searchParams.get("assignment") === "mine";
      return route.fulfill({ json: queuePage(request, mine ? [] : cases) });
    }
    return route.fulfill({ json: cases.find(item => path === `/api/cases/${item.id}`) ?? {} });
  });
  await mockAccounts(page);
  await page.goto("/");
  await page.getByText(/Could not load the queue/).waitFor();
  failPath = "";
  await page.getByRole("button", { name: "Retry queue" }).click();
  const available = page.getByRole("button", { name: "Available to review" });
  const search = page.getByPlaceholder("Find a case or service");
  const sort = page.getByRole("columnheader", { name: "Decision deadline" });
  const last = page.getByRole("link", { name: "Review criteria" }).last();
  const pager = page.getByRole("navigation", { name: "Case pagination" });
  const pageButton = name => pager.getByRole("button", { name, exact: true });
  const size = pager.getByRole("combobox", { name: "Rows per page" });
  const range = async (start, end, total) => {
    await pager.getByText(`Showing ${start}–${end} of ${total}`, { exact: true }).waitFor();
    assert.equal(await page.locator("tbody tr").count(), end - start + 1);
  };
  await page.getByText("Processing", { exact: true }).waitFor();
  await page.getByText(/Last updated/).waitFor();
  await checkContrast(page, [".queue-summary strong", ".case-link", ".badge", ".copilot-toggle"]);
  await page.setViewportSize({ width: 390, height: 844 });
  assert((await page.locator("tbody tr").first().boundingBox()).y <= 350);
  assert((await page.locator(".queue-filter-toggle").boundingBox()).height >= 44);
  await checkContrast(page, [".queue-total", ".card-label", ".queue-filter-toggle"]);
  await page.setViewportSize({ width: 1280, height: 720 });
  const density = page.getByRole("button", { name: "Compact rows" });
  const rowHeight = () => page.locator("tbody tr").first().evaluate(row => row.offsetHeight);
  const compactHeight = await rowHeight();
  await density.click();
  await page.locator('.queue-panel[data-compact="false"]').waitFor();
  assert(await rowHeight() > compactHeight);
  await density.click();
  await page.locator('.queue-panel[data-compact="true"]').waitFor();
  assert.equal(await rowHeight(), compactHeight);
  await range(1, 10, 30);
  assert(await pageButton("Previous page").isDisabled());
  await size.selectOption("25");
  await range(1, 25, 30);
  await pageButton("Next page").click();
  await range(26, 30, 30);
  assert(await pageButton("Next page").isDisabled());
  await size.selectOption("50");
  await range(1, 30, 30);
  await size.selectOption("10");
  await range(1, 10, 30);
  await pageButton("Page 2").click();
  await range(11, 20, 30);
  const refresh = await page.waitForResponse(response => new URL(response.url()).pathname === "/api/cases",
    { timeout: 20000 });
  assert.equal(new URL(refresh.url()).searchParams.get("page"), "2");
  await range(11, 20, 30);
  await pageButton("Previous page").click();
  await range(1, 10, 30);
  await page.getByRole("link", { name: "PA-0001051", exact: true }).click();
  await page.getByText("Case 10 of 30").waitFor();
  await page.getByRole("link", { name: "Next case" }).click();
  await page.getByRole("heading", { name: "PA-0001052" }).waitFor();
  await page.getByText("Case 11 of 30").waitFor();
  await page.locator(".back-link").click();
  await range(11, 20, 30);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await search.fill("pa-0001042");
  await range(1, 1, 1);
  const numberLink = page.getByRole("link", { name: "PA-0001042", exact: true });
  assert.equal(await numberLink.getAttribute("href"), "/cases/MRI-100");
  await page.getByRole("button", { name: "Copy case ID PA-0001042" }).click();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), "PA-0001042");
  await search.fill("EXT-101");
  await page.getByRole("link", { name: "PA-0001043", exact: true }).waitFor();
  assert.equal(await page.locator(".queue-id a").innerText(), "PA-0001043");
  await search.clear();
  await range(1, 10, 30);
  const updated = page.locator(".queue-context time");
  assert(await updated.evaluate(time => time.innerText === new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium", timeStyle: "medium", timeZone: "UTC",
  }).format(new Date(time.dateTime)) + " UTC"));
  const helpButton = page.getByRole("button", { name: "Help", exact: true });
  const guide = page.getByRole("dialog", { name: "Keyboard shortcuts" });
  await helpButton.press("Enter");
  await guide.getByText("Reviewing evidence").waitFor();
  await page.keyboard.press("/");
  assert(await guide.evaluate(el => el.contains(document.activeElement)));
  await page.keyboard.press("Escape");
  assert(await helpButton.evaluate(el => el === document.activeElement));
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
  for (const width of [320, 375, 390, 768, 781, 1024, 1100, 1200, 1280, 1366]) {
    await page.setViewportSize({ width, height: 720 });
    const toggle = page.getByRole("button", { name: "Copilot", exact: true });
    const scroller = page.locator(".workbench-scroll");
    const initial = await toggle.boundingBox();
    assert(initial.x + initial.width <= width && initial.y + initial.height <= 720);
    assert(initial.height >= 56 && initial.width >= 56);
    assert(720 - initial.y - initial.height >= 24);
    assert.equal(await toggle.locator("span").isVisible(), width > 640);
    await scroller.evaluate(node => node.scrollTop = node.scrollHeight);
    assert.deepEqual(await toggle.boundingBox(), initial);
    assert((await scroller.boundingBox()).height <= initial.y);
    const layout = () => scroller.evaluate(node => ({
      width: node.clientWidth, height: node.clientHeight, scrollTop: node.scrollTop,
      row: node.querySelector("tbody tr:last-child").getBoundingClientRect().toJSON(),
    }));
    const before = await layout();
    await toggle.click();
    const drawer = await page.locator("#copilot-drawer").boundingBox();
    assert.deepEqual(await layout(), before, "Opening Copilot at " + width);
    assert(drawer.y + drawer.height <= initial.y);
    assert(await page.locator(".queue-panel").evaluate(node =>
      node.querySelector(".case-table").getBoundingClientRect().right <= node.getBoundingClientRect().right + 1));
    await toggle.click();
    assert.deepEqual(await layout(), before, "Closing Copilot at " + width);
    await scroller.evaluate(node => node.scrollTop = 0);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), String(width));
    assert(await page.locator(".masthead").evaluate(el => el.offsetHeight < (innerWidth <= 900 ? 130 : 75)), String(width));
    assert(await pager.evaluate(el => el.scrollWidth <= el.clientWidth), String(width));
    assert(await page.locator(".queue-panel .table-overflow").evaluate(el => el.scrollWidth <= el.clientWidth), String(width));
    const first = page.locator("tbody tr").first();
    assert(await first.locator("td").evaluateAll(cells => cells.every(cell =>
      cell.clientWidth > 0 && cell.scrollWidth <= cell.clientWidth + 1)), String(width));
    assert(await first.locator(".queue-id a").evaluate(link => {
      const text = document.createRange();
      text.selectNodeContents(link);
      return text.getClientRects().length === 1 && link.offsetHeight >= 24;
    }), String(width));
  }
  await page.setViewportSize({ width: 375, height: 812 });
  await pageButton("Page 2").click();
  await range(11, 20, 30);
  const filters = page.getByRole("button", { name: /^Filters/ });
  const done = page.getByRole("button", { name: "Done", exact: true });
  await filters.press("Enter");
  await page.getByRole("dialog", { name: "Filter and sort cases" }).waitFor();
  assert(await page.locator("dialog[open] select").first().evaluate(el => el === document.activeElement));
  await page.keyboard.press("Escape");
  assert(await filters.evaluate(el => el === document.activeElement));
  await filters.click();
  await page.getByRole("combobox", { name: "Status", exact: true }).selectOption("needs_review");
  await done.click();
  await page.getByRole("button", { name: "Filters (1)" }).waitFor();
  await range(1, 10, 29);
  await page.getByRole("button", { name: /Remove status/ }).click();
  await range(1, 10, 30);
  await filters.click();
  await page.getByRole("combobox", { name: "Sort by" }).selectOption("deadline:desc");
  await done.click();
  await page.locator("tbody tr").first().getByRole("link", { name: "PA-0001071" }).click();
  const panels = page.getByRole("group", { name: "Case panels" });
  await panels.waitFor();
  assert(await panels.evaluate(el => el.scrollWidth > el.clientWidth));
  await panels.getByRole("button", { name: "Overview" }).press("End");
  const history = panels.getByRole("button", { name: "History" });
  assert(await history.evaluate(el => el === document.activeElement && el.getBoundingClientRect().right <= innerWidth));
  await history.press("Enter");
  await page.getByRole("heading", { name: "Case history" }).waitFor();
  await page.locator(".back-link").click();
  await filters.click();
  await page.getByRole("combobox", { name: "Sort by" }).selectOption("");
  await done.click();
  await page.setViewportSize({ width: 1280, height: 720 });
  const overdue = page.getByRole("button", { name: /^Overdue/ });
  const upcoming = page.getByRole("button", { name: /^Due within 24h/ });
  await overdue.click();
  await range(1, 1, 1);
  await upcoming.click();
  await range(1, 10, 29);
  await upcoming.click();
  await range(1, 10, 30);
  const status = page.getByRole("combobox", { name: "Status", exact: true });
  await status.selectOption("needs_review");
  await page.getByRole("combobox", { name: "Assignment" }).selectOption("mine");
  await page.getByText(/No cases match/).waitFor();
  assert.equal(await status.inputValue(), "needs_review");
  await page.getByRole("button", { name: "Clear filters" }).click();
  await range(1, 10, 30);
  await available.click();
  await range(1, 10, 29);
  await search.fill("MRI");
  await sort.getByRole("button").click();
  await search.fill("no-such-case");
  await page.getByText(/No cases match/).waitFor();
  await search.fill("MRI");
  await range(1, 10, 29);
  assert.equal(await sort.getAttribute("aria-sort"), "ascending");
  await pageButton("Page 3").click();
  await range(21, 29, 29);
  await last.scrollIntoViewIfNeeded();
  const offset = await page.locator(".workbench-scroll").evaluate(node => node.scrollTop);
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
  await page.getByRole("heading", { name: "PA-0001070" }).waitFor();
  await next.click();
  await page.getByRole("heading", { name: "PA-0001071" }).waitFor();
  await page.getByRole("navigation").getByRole("link", { name: "Review queue" }).click();
  await range(21, 29, 29);
  await page.waitForFunction(y => Math.abs(document.querySelector(".workbench-scroll").scrollTop - y) < 5, offset);
  assert.equal(await available.getAttribute("aria-pressed"), "true");
  assert.equal(await search.inputValue(), "MRI");
  await help.click();
  assert.equal(await shortcut.isChecked(), false);
  await shortcut.check();
  await help.click();
  await page.keyboard.press("/");
  assert(await search.evaluate(input => input === document.activeElement));
  assert.equal(await sort.getAttribute("aria-sort"), "ascending");
  await switchMockAccount(page, "provider");
  await page.getByRole("link", { name: "Provider inbox" }).waitFor();
  await helpButton.click();
  assert.equal(await guide.getByText("Reviewing evidence").count(), 0);
  await guide.getByRole("button", { name: "Close help" }).click();
  assert.equal(await search.inputValue(), "");
  assert.equal(await available.count(), 0);
  assert.equal(await last.count(), 0);
  await page.setViewportSize({ width: 375, height: 812 });
  await filters.click();
  assert.equal(await page.locator('td[data-field="assignment"]').count(), 0);
  assert.equal(await page.getByRole("combobox", { name: "Assignment" }).count(), 0);
  assert.equal(await page.locator('.queue-sort option[value="assignment:asc"]').count(), 0);
  await done.click();
  await page.setViewportSize({ width: 1280, height: 720 });
  await switchMockAccount(page, "physician");
  await pageButton("Page 3").click();
  await range(21, 30, 30);
  await last.click();
  const reason = page.getByLabel("Reason", { exact: true });
  await reason.fill("Synthetic draft");
  await helpButton.click();
  await page.keyboard.press("Escape");
  assert.equal(await reason.inputValue(), "Synthetic draft");
  page.once("dialog", dialog => dialog.dismiss());
  await page.getByRole("link", { name: "Previous case" }).click();
  assert.equal(await reason.inputValue(), "Synthetic draft");
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("link", { name: "Previous case" }).click();
  await page.getByRole("heading", { name: "PA-0001070" }).waitFor();
  assert.equal(await reason.inputValue(), "");
  assert.deepEqual(errors, []);
  console.log("PASS queue actions, return position, search, sorting and account isolation");
} finally {
  await browser.close();
}
