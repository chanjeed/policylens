import { mockAccounts } from "./mock-accounts.mjs";
// Synthetic fixtures and intercepted API requests only.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(12000);
  const entry = { id: "synthetic", document_version: 2, status: "needs_review", received_at: "2026-10-01T10:00:00Z" };
  const example = {
    case_id: "CASE-FB-001", digest: "a".repeat(64), plan_id: "DEMO", policy_id: "SYN-001",
    service_code: "SYN-SVC-001", expected_recommendation: "approve",
    expected_criteria: [{ criterion_id: "C1", result: "met", citation: {
      path: "feedback/example.pdf", page: 1, excerpt: "Synthetic evidence",
    } }],
  };
  const candidate = { decision_id: "test-signature", status: "pending", feedback_code: "missing_evidence", synthetic_id: null };
  const review = () => ({ candidate, fixtures: candidate.status === "selected" ? [example] : [] });
  const signatures = [], updates = [];
  let account = "physician", reads = 0, conflict = true;
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const role = account === "second-physician" ? "physician" : account;
    const json = data => route.fulfill({ json: data });
    if (path === "/api/session") return json({ account, role, capabilities: role === "physician" ?
      ["review_documents", "decide"] : ["review_documents"] });
    if (path === "/api/cases/synthetic") return json({ ...entry, approval_reason_optional: true,
      already_signed: entry.second_review_pending && account === "physician" });
    if (path === "/api/cases/synthetic/decisions") {
      signatures.push(request.postDataJSON());
      entry.second_review_pending = signatures.length === 1;
      if (entry.second_review_pending) entry.first_outcome = "approved";
      if (!entry.second_review_pending) entry.final_decision = entry.status = "approved";
      return json(entry);
    }
    assert.equal(role, "physician");
    assert.equal(entry.final_decision, "approved");
    if (path === "/api/cases/synthetic/feedback") {
      reads++;
      return json(review());
    }
    assert.equal(path, "/api/cases/synthetic/feedback/test-signature");
    assert.equal(request.method(), "POST");
    const body = request.postDataJSON();
    updates.push(body);
    if (body.status === "accepted" && conflict) {
      conflict = false;
      example.digest = "b".repeat(64);
      example.expected_criteria[0].citation.excerpt = "Revised evidence";
      return route.fulfill({ status: 409 });
    }
    candidate.status = body.status;
    candidate.synthetic_id = body.synthetic_id ?? null;
    return json(review());
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const sign = async code => {
    await page.getByLabel("Outcome", { exact: true }).selectOption("approved");
    await page.getByLabel("Reason", { exact: true }).fill("Synthetic review");
    if (code) await page.getByLabel("Feedback category (optional)").selectOption(code);
    await button("Record decision").click();
    await button("Confirm approval").click();
  };
  await mockAccounts(page);
  await page.goto("/cases/synthetic");
  await button("Go to decision").click();
  await page.locator("#decision-heading:focus").waitFor();
  assert.equal(signatures.length, 0);
  const reason = page.getByLabel("Reason", { exact: true });
  await page.getByLabel("Outcome", { exact: true }).selectOption("denied");
  await reason.fill("   ");
  await button("Record decision").click();
  await page.getByText("Enter a reason for your decision.").waitFor();
  assert(await reason.evaluate(node => node === document.activeElement));
  assert.equal(await reason.getAttribute("aria-invalid"), "true");
  assert.equal(await reason.getAttribute("aria-describedby"), "decision-reason-error");
  await reason.fill(" Denied ");
  await button("Record decision").click();
  await page.getByText("Enter at least 8 characters.").waitFor();
  await reason.fill("Synthetic denial");
  assert.equal(await reason.getAttribute("aria-invalid"), null);
  await button("Record decision").click();
  await button("Confirm denial").waitFor();
  const dialog = page.getByRole("dialog");
  assert.deepEqual(await dialog.locator("dt").allTextContents(), ["Case ID", "Service", "Document version", "Decision"]);
  assert.equal(await dialog.locator(".badge-critical").innerText(), "Denial");
  await dialog.getByText("Synthetic denial").waitFor();
  await button("Back to editing").click();
  assert.equal(await reason.inputValue(), "Synthetic denial");
  assert.equal(signatures.length, 0);
  await sign();
  await page.getByText(/Waiting for another physician/).waitFor();
  assert.equal(await button("Record decision").count(), 0);
  assert.equal(reads, 0);
  const signature = { document_version: 2, outcome: "approved", reason: "Synthetic review" };
  assert.deepEqual(signatures, [signature]);
  account = "second-physician";
  await page.reload();
  await page.getByRole("heading", { name: "Second reviewer decision" }).waitFor();
  assert.deepEqual(await page.locator("#outcome option:enabled").allTextContents(), ["Approve"]);
  await page.locator("#outcome").selectOption("approved");
  await button("Record decision").click();
  await button("Confirm approval").waitFor();
  await button("Back to editing").click();
  await sign("missing_evidence");
  await button("Select for evaluation").click();
  assert.equal(await button("Go to decision").count(), 0);
  assert.deepEqual(signatures[1], { ...signature, feedback_code: "missing_evidence" });
  await page.getByLabel("Synthetic example").selectOption(example.case_id);
  await page.getByText(/Synthetic evidence/).waitFor();
  assert.deepEqual(updates, [{ status: "selected", document_version: 2 }]);
  const accept = button("Accept example");
  const reviewed = page.getByRole("checkbox", { name: /I reviewed the synthetic example/ });
  await accept.click();
  assert.equal(updates.length, 1);
  await reviewed.check();
  await accept.click();
  await page.getByRole("alert").filter({ hasText: "candidate or example changed" }).waitFor();
  await page.getByText(/Revised evidence/).waitFor();
  assert.equal(await reviewed.isChecked(), false);
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await reviewed.check();
  await accept.click();
  await page.getByText("Accepted example · CASE-FB-001").waitFor();
  assert.deepEqual(updates.slice(1), ["a", "b"].map(prefix => ({
    document_version: 2, status: "accepted", synthetic_id: example.case_id, fixture_digest: prefix.repeat(64),
  })));
  assert.equal(await button("Dismiss candidate").count(), 0);
  candidate.status = "pending";
  candidate.synthetic_id = null;
  await page.reload();
  page.once("dialog", dialog => dialog.accept());
  await button("Dismiss candidate").click();
  await page.getByText("Dismissed", { exact: true }).waitFor();
  assert.deepEqual(updates.at(-1), { status: "dismissed", document_version: 2 });
  const before = reads;
  account = "nurse";
  await page.reload();
  await page.getByRole("heading", { name: "Case overview" }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Evaluation candidate" }).count(), 0);
  assert.equal(reads, before);
  console.log("PASS feedback classification, second signature, fixture review, conflict, dismissal and role isolation");
} finally {
  await browser.close();
}
