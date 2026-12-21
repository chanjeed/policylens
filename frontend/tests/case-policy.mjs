// Review an applied edition without a database or a live API.
import assert from "node:assert/strict";
import { checkContrast } from "./check-contrast.mjs";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const policy = await readFile(new URL("../../dataset/synthetic_policies/pdf/SYN-001_v1_Lumbar_MRI.pdf", import.meta.url));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(12000);
  const errors = [];
  const requests = [];
  page.on("pageerror", error => errors.push(error.name));
  const button = name => page.getByRole("button", { name, exact: true });
  const preview = page.getByRole("region", { name: "Policy preview" });
  const entry = {
    id: "synthetic", document_version: 2, status: "ready", received_at: "2026-10-01T10:00:00Z",
    policy_id: "SYN-001", policy_version: "1", ai_recommendation: "pend_for_review",
    applied_policy: { title: "Lumbar MRI", id: "SYN-001", version: "1", record_id: "edition-1" },
    criteria: [{
      criterion_id: "C2", description: "Conservative care", status: "met",
      policy_page: 4, supporting_policy_pages: [5, 4],
      citation: { document_id: "chart", page: 2, text: "Clinical excerpt" },
    }, { criterion_id: "C3", description: "Duration", status: "not_met" },
    { criterion_id: "C4", description: "Exam", status: "unclear" }],
  };
  let role = "nurse";
  let status = 200;
  await page.route("**/api/**", route => {
    const request = route.request();
    const url = new URL(request.url());
    assert.equal(request.method(), "GET");
    if (url.pathname === "/api/session") return route.fulfill({
      json: { role, account: role, capabilities: role === "provider" ? [] : ["review_documents"] },
    });
    if (url.pathname === "/api/demo-accounts") return route.fulfill({ json: [] });
    if (url.pathname === "/api/cases/synthetic") return route.fulfill({ json: entry });
    if (url.pathname === "/api/cases/synthetic/documents/chart") return route.fulfill({ status: 204 });
    assert.equal(url.pathname, "/api/cases/synthetic/policy/pdf");
    requests.push(Object.fromEntries(url.searchParams));
    return status === 200
      ? route.fulfill({ contentType: "application/pdf", body: policy })
      : route.fulfill({ status, json: { detail: "unavailable" } });
  });

  const jump = async (name, number) => {
    await button(name).click();
    const frame = preview.getByTitle(`Policy page ${number}`);
    await frame.waitFor();
    const src = await frame.getAttribute("src");
    assert.ok(src.startsWith("blob:") && src.endsWith(`#page=${number}`));
    assert.equal(await preview.getByRole("link").getAttribute("href"),
      `/api/cases/synthetic/policy/pdf?document_version=${entry.document_version}&record_id=${entry.applied_policy.record_id}#page=${number}`);
    return src.split("#")[0];
  };
  await page.goto("/cases/synthetic");
  const recommendation = page.locator(".recommendation");
  for (const source of [undefined, "unknown", "no_model", "scripted"]) {
    entry.recommendation_source = source;
    await page.reload();
    await recommendation.getByRole("heading", { name: "Manual review required", exact: true }).waitFor();
    assert.equal(await recommendation.locator(".badge").count(), 0);
    assert.doesNotMatch(await recommendation.innerText(), /Source unverified|No model call|Scripted demo|Model-assisted/);
  }
  entry.recommendation_source = "model";
  await page.reload();
  await recommendation.getByRole("heading", { name: "AI recommendation", exact: true }).waitFor();
  assert.doesNotMatch(await recommendation.innerText(), /Model-assisted/);
  await recommendation.getByText("1 met · 1 not met · 1 unclear").waitFor();
  await page.getByText("Check the evidence for 2 flagged criteria.").waitFor();
  await checkContrast(page, [".case-guidance .primary", ".recommendation .badge", ".recommendation .citation-link"]);
  assert.equal(await button("Go to decision").count(), 0);
  assert(await recommendation.getByText("Duration (Not met)").isHidden());
  await recommendation.getByText("Flagged items (2)").click();
  await recommendation.getByText("Duration (Not met)").waitFor();
  await recommendation.getByText("Exam (Unclear)").waitFor();
  const human = page.getByRole("region", { name: "Human review" });
  await human.getByText("No final decision recorded").waitFor();
  const help = recommendation.getByText("How to verify this recommendation");
  await help.click();
  await recommendation.getByText(/Compare the policy wording/).waitFor();
  await help.click();
  await button("Overview").press("ArrowRight");
  assert(await button("Policy & evidence").evaluate(node => node === document.activeElement));
  assert.equal(await button("Overview").getAttribute("aria-pressed"), "true");
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { name: "Policy criteria" }).waitFor();
  await button("Policy & evidence").press("Home");
  assert(await button("Overview").evaluate(node => node === document.activeElement));
  await page.keyboard.press("Enter");
  await button("Review criteria").click();
  await page.locator("#criteria-title:focus").waitFor();
  await button("Review flagged criteria (2)").click();
  await page.getByText("Lumbar MRI · SYN-001 · Version 1").waitFor();
  const filters = page.getByRole("group", { name: "Filter policy criteria" });
  assert.equal(await button("Needs attention 2").getAttribute("aria-pressed"), "true");
  assert.deepEqual(await page.locator(".criterion-list h3").allTextContents(), ["Duration", "Exam"]);
  await button("Overview").click();
  await button("Review criteria").click();
  await page.locator("#criteria-title:focus").waitFor();
  assert.equal(await button("Needs attention 2").getAttribute("aria-pressed"), "true");
  assert.deepEqual(await page.locator(".criterion-list h3").allTextContents(), ["Duration", "Exam"]);
  await button("Review all criteria (3)").click();
  assert.equal(await button("All 3").getAttribute("aria-pressed"), "true");
  await button("Review criteria").click();
  await page.locator("#criteria-title:focus").waitFor();
  for (const [name, expected] of [
    ["Needs attention 2", ["Duration", "Exam"]],
    ["Not met 1", ["Duration"]],
    ["Unclear 1", ["Exam"]],
    ["Met 1", ["Conservative care"]],
    ["All 3", ["Conservative care", "Duration", "Exam"]],
  ]) {
    const control = filters.getByRole("button", { name, exact: true });
    await control.click();
    assert.equal(await control.getAttribute("aria-pressed"), "true");
    assert.deepEqual(await page.locator(".criterion-list h3").allTextContents(), expected);
  }
  assert.equal(requests.length, 0);
  const url = await jump("View policy", 1);
  assert.equal(await jump("Policy p.4", 4), url);
  await page.setViewportSize({ width: 375, height: 812 });
  assert.equal(await jump("Policy p.5", 5), url);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(requests, [{ document_version: "2", record_id: "edition-1" }]);
  await button("Close policy").click();
  assert(await button("Policy p.5").evaluate(node => node === document.activeElement));
  await page.waitForFunction(async path => fetch(path).then(() => false, () => true), url);

  await jump("Policy p.4", 4);
  await button("Evidence · p. 2").click();
  await page.locator("#evidence-title:focus").waitFor();
  await page.getByText("Clinical excerpt").waitFor();
  assert.equal(await page.getByTitle("Evidence page 2").getAttribute("src"), "/api/cases/synthetic/documents/chart#page=2");
  assert.equal(await preview.count(), 0);

  status = 404;
  await button("View policy").click();
  await preview.getByText("Policy PDF unavailable.").waitFor();
  assert.equal(await preview.locator("iframe, a").count(), 0);
  status = 200;
  await jump("Retry policy", 1);
  entry.document_version++;
  entry.criteria = entry.criteria.slice(0, 1);
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  await preview.waitFor({ state: "detached" });
  await recommendation.getByText("All policy criteria met (1).").waitFor();
  assert.equal(await button("Review flagged criteria (2)").count(), 0);
  await jump("View policy", 1);
  assert.equal(requests.at(-1).document_version, "3");
  entry.applied_policy.record_id = "edition-2";
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  await preview.waitFor({ state: "detached" });

  status = 409;
  await button("View policy").click();
  await preview.getByText(/The case changed/).waitFor();
  assert.equal(requests.at(-1).record_id, "edition-2");
  entry.applied_policy = null;
  await button("Refresh case").click();
  await button("View policy").waitFor({ state: "detached" });
  assert.equal(await button("Policy p.4").count(), 0);
  await button("Evidence · p. 2").waitFor();
  entry.criteria.push({
    criterion_id: "C4", description: "Exam", status: "unclear",
    reason: "Exam date not verified.", citation: entry.criteria[0].citation,
  });
  await page.reload();
  await recommendation.getByText("Exam date not verified.").waitFor();
  await button("View source · p. 2").click();
  await page.locator("#evidence-title:focus").waitFor();
  entry.criteria.pop();
  entry.second_review_pending = true;
  await page.reload();
  await human.getByText("Awaiting second review").waitFor();
  entry.second_review_pending = false;
  entry.final_decision = "approved";
  await page.reload();
  await human.getByText("Approved", { exact: true }).waitFor();
  assert.equal(await button("Review criteria").count(), 0);
  role = "provider";
  await page.reload();
  await button("Overview").waitFor();
  assert.equal(await button("Policy & evidence").count(), 0);
  assert.equal(await button("Go to decision").count(), 0);
  await button("Overview").press("ArrowRight");
  assert(await button("Documents").evaluate(node => node === document.activeElement));
  assert.equal(await recommendation.count(), 0);
  assert.equal(await human.count(), 0);
  assert.deepEqual(errors, []);
  console.log("PASS applied edition, primary and supporting pages, evidence, stale and unavailable PDFs, role boundary");
} finally {
  await browser.close();
}
