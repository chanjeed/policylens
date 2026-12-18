import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 375, height: 812 } });
  page.setDefaultTimeout(8000);
  const button = name => page.getByRole("button", { name, exact: true });
  let role;
  let entry;
  const posts = [];
  await page.route("**/api/**", route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/session") return route.fulfill({ json: { account: role, role, capabilities: [] } });
    if (req.method() === "POST") {
      posts.push([path, req.postDataJSON()]);
      if (posts.length === 1) return route.fulfill({ status: 503, json: {} });
      entry.status = "withdrawn";
      return route.fulfill({ json: { status: entry.status } });
    }
    return route.fulfill({ json: entry });
  });
  for (role of ["nurse", "physician", "provider", "intake"]) {
    entry = { id: "demo", status: "pended_info", document_version: 1,
      information_requests: [{ id: "info", sent_at: "2026-12-01T00:00:00Z", due_at: "2026-12-02T00:00:00Z" }] };
    await page.goto("/cases/demo");
    await page.locator(".case-timing").waitFor();
    if (role === "nurse" || role === "physician") {
      assert.equal(await button("Withdraw request").count(), 0);
      continue;
    }
    if (role === "provider") await button("Submit response").waitFor();
    await button("Withdraw request").click();
    const reason = page.getByLabel("Reason for withdrawal");
    const confirm = button("Confirm withdrawal");
    assert(await confirm.evaluate(node => node.classList.contains("danger")));
    await reason.fill("  ");
    assert(await confirm.isDisabled());
    await reason.fill("  Duplicate  ");
    if (role === "intake") {
      assert(await confirm.isDisabled());
      await page.getByRole("dialog").getByRole("checkbox").check();
    } else {
      await confirm.click();
      await page.getByRole("dialog").getByRole("alert").waitFor();
      assert.equal(await reason.inputValue(), "  Duplicate  ");
    }
    await confirm.click();
    await page.locator(".case-timing").getByText("Withdrawn").waitFor();
    assert.equal(await button("Withdraw request").count(), 0);
    assert.equal(await button("Submit response").count(), 0);
    assert.deepEqual(posts.at(-1), ["/api/cases/demo/withdraw", { reason: "Duplicate", requester_confirmed: role === "intake" }]);
  }
  assert.equal(posts.length, 3);
  console.log("PASS withdrawal roles, required confirmation, retry and pending response closure");
} finally {
  await browser.close();
}
