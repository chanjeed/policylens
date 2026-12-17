// Local UI contract test. All API responses are synthetic.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  const decisions = [];
  const errors = [];
  let role = "intake";
  let candidates = ["first", "second"];
  page.on("pageerror", error => errors.push(error.name));
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/session") {
      return route.fulfill({ json: { role, account: role, capabilities: ["intake"] } });
    }
    if (path === "/api/cases") return route.fulfill({ json: { cases: [] } });
    let id = path.split("/")[3];
    if (path === "/api/cases/new/duplicate") {
      const body = request.postDataJSON();
      decisions.push(body);
      candidates = candidates.filter(item => item !== body.candidate_id);
      if (body.decision === "merge") id = body.candidate_id;
    }
    if (id === "alias") id = "second";
    return route.fulfill({ json: {
      id, status: "received", urgency: "standard", document_version: 1,
      received_at: "2026-11-15T12:00:00Z", duplicate_candidates: candidates,
      duplicate_case_numbers: { first: "PA-0001042", second: "PA-0001043" },
    } });
  });
  const review = page.getByRole("region", { name: "Possible duplicate" });
  await page.goto("/cases/new");
  await review.getByRole("button", { name: "Keep separate" }).first().click();
  await review.getByText(/Compare case PA-0001042/).waitFor({ state: "detached" });
  await review.getByText(/Compare case PA-0001043/).waitFor();
  assert.equal(await review.getByRole("link").getAttribute("href"), "/cases/second");
  page.once("dialog", dialog => {
    assert.match(dialog.message(), /PA-0001043/);
    return dialog.dismiss();
  });
  await review.getByText("Merge cases").click();
  page.once("dialog", dialog => dialog.accept());
  await review.getByText("Merge cases").click();
  await page.waitForURL("**/cases/second");
  assert.deepEqual(decisions, [
    { candidate_id: "first", decision: "separate" },
    { candidate_id: "second", decision: "merge" },
  ]);
  role = "provider";
  candidates = ["third"];
  await page.goto("/cases/alias");
  await page.waitForURL("**/cases/second");
  await page.getByRole("heading", { name: "second", exact: true }).waitFor();
  assert.equal(await review.count(), 0);
  await page.goto("/");
  await page.getByRole("button", { name: "New Authorization Request" }).click();
  await page.getByLabel("Provider NPI").waitFor();
  assert.equal(await page.locator("[name=external_id]").count(), 0);
  assert.deepEqual(errors, []);
  console.log("PASS separate, cancel merge, merge, alias redirect, intake-only review and provider fields");
} finally {
  await browser.close();
}
