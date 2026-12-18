import { mockAccounts, switchMockAccount } from "./mock-accounts.mjs";
import { queuePage } from "./mock-queue.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const entry = { id: "PA-112", status: "needs_review", assigned_to: null, document_version: 1 };
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  let role = "intake";
  let conflict = false;
  await page.route("**/api/**", route => {
    const request = route.request();
    const { pathname, searchParams } = new URL(request.url());
    const json = data => route.fulfill({ json: data });
    if (pathname === "/api/session") {
      if (request.method() === "POST") role = request.postDataJSON().username;
      return json({ account: role, role, capabilities: ["nurse", "physician"].includes(role) ? ["review_documents"] : [] });
    }
    if (pathname === "/api/cases") {
      const filter = searchParams.get("assignment");
      const show = !filter || entry.assigned_to === (filter === "mine" ? role : null);
      return json(queuePage(request, show ? [entry] : []));
    }
    if (pathname === "/api/cases/assignees") {
      return json({ assignees: ["nurse", "physician"].map(account => ({ account, role: account })) });
    }
    if (pathname === "/api/cases/PA-112") return json(entry);
    if (pathname === "/api/cases/PA-112/assignment") {
      assert.equal(request.method(), "POST");
      const body = request.postDataJSON();
      assert.equal(body.expected_assigned_to, entry.assigned_to);
      if (conflict) {
        entry.assigned_to = "nurse";
        return route.fulfill({ status: 409, json: { detail: "assignment_conflict" } });
      }
      entry.assigned_to = body.assigned_to;
      return json({ assigned_to: entry.assigned_to });
    }
    return json({});
  });
  await mockAccounts(page);
  await page.goto("/");
  const detail = page.getByRole("region", { name: "Case assignment" });
  const button = name => detail.getByRole("button", { name, exact: true });
  const switchAccount = account => switchMockAccount(page, account);
  const filter = page.getByRole("combobox", { name: "Assignment", exact: true });
  const open = () => page.getByRole("link", { name: entry.id }).click();
  const assign = async account => {
    await detail.getByText("Change reviewer").click();
    await detail.getByLabel("Assign reviewer").selectOption(account);
    await button("Assign").click();
  };
  const assigned = label => detail.locator("strong").filter({ hasText: label }).waitFor();
  await filter.selectOption("unassigned");
  await open();
  await assign("nurse");
  await assigned("Nurse reviewer");
  await page.getByRole("navigation").getByRole("link", { name: "Review queue" }).click();
  await page.getByText("No cases match these filters.").waitFor();
  await switchAccount("nurse");
  await filter.selectOption("mine");
  await page.getByRole("cell", { name: "Nurse reviewer" }).waitFor();
  await open();
  await assign("physician");
  await assigned("Physician reviewer");
  await switchAccount("physician");
  await button("Unassign").click();
  await assigned("Unassigned");
  await page.getByRole("button", { name: "Policy & evidence" }).click();
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  await button("Assign to me").click();
  await assigned("Physician reviewer");
  conflict = true;
  await button("Unassign").click();
  await assigned("Nurse reviewer");
  await switchAccount("provider");
  await page.getByRole("heading", { name: entry.id }).waitFor();
  assert.equal(await detail.count(), 0);
  console.log("PASS case assignment, queue filters, optional review, stale updates and provider isolation");
} finally {
  await browser.close();
}
