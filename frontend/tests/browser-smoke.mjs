import { signIn } from "./sign-in.mjs";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
if (!["127.0.0.1", "localhost", "[::1]"].includes(base.hostname)) {
  throw new Error("Run browser smoke checks against a loopback synthetic deployment.");
}

const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
if (evidence) await mkdir(evidence, { recursive: true });
const externalId = `UI-SMOKE-${randomUUID().slice(0, 8)}`;
const browser = await chromium.launch();

try {
  const page = await browser.newPage({ deviceScaleFactor: evidence ? 2 : 1 });
  const waitForHeading = (name) => page.getByRole("heading", { name, exact: true }).waitFor();
  const capture = (name) => evidence && page.screenshot({ path: `${evidence}/${name}.png`, fullPage: true });

  await page.goto(base.href);
  await signIn(page, "intake");
  await waitForHeading("Review queue");
  await page.getByRole("button", { name: "New intake" }).click();
  await page.getByRole("button", { name: "Portal JSON" }).click();
  await page.getByRole("textbox", { name: "Or paste a JSON submission" }).fill(JSON.stringify({
    external_id: externalId,
    provider_id: "provider-demo",
    member_id: "SYN-MEMBER-UI-01",
    service_code: "SYN-SVC-001",
    plan_id: "DEMO-HEALTH",
    urgency: "expedited",
    diagnosis_codes: ["M54.50"],
  }));
  const submitted = page.waitForResponse(r => new URL(r.url()).pathname === "/api/intakes/json");
  await page.getByRole("button", { name: "Submit request" }).click();
  const { case_number: caseNumber } = await (await submitted).json();
  assert.match(caseNumber, /^PA-\d{7}$/);
  const queuedCase = page.getByRole("link", { name: caseNumber, exact: true });
  await queuedCase.waitFor();
  const receipt = page.getByRole("link", { name: "View case", exact: true });
  await receipt.waitFor();
  assert.equal(await receipt.getAttribute("href"), await queuedCase.getAttribute("href"));
  const row = page.getByRole("row").filter({ has: queuedCase });
  await row.getByText("Expedited", { exact: true }).waitFor();
  const expedited = page.getByRole("button", { name: /^Expedited/ });
  await expedited.click();
  assert.equal(await expedited.getAttribute("aria-pressed"), "true");
  await queuedCase.waitFor();
  await expedited.click();
  const deadline = page.getByRole("columnheader", { name: "Decision deadline" });
  await deadline.getByRole("button").click();
  assert.equal(await deadline.getAttribute("aria-sort"), "ascending");
  await deadline.getByRole("button").click();
  assert.equal(await deadline.getAttribute("aria-sort"), "descending");
  await deadline.getByRole("button").click();
  await capture("review-queue");

  await queuedCase.click();
  await waitForHeading(caseNumber);
  await waitForHeading("Information request draft");
  await page.getByRole("region", { name: "Information request draft" }).getByText("Attachments", { exact: true }).waitFor();
  await waitForHeading("Extracted submission fields");
  await page.getByRole("button", { name: "Edit Service code", exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Policy & evidence" }).count(), 0);
  assert.equal(await page.getByRole("heading", { name: "Reviewer decision", exact: true }).count(), 0);

  const detailUrl = new URL("/api" + new URL(page.url()).pathname, base).href;
  const readCase = async () => {
    const response = await page.request.get(detailUrl);
    assert.equal(response.status(), 200);
    return response.json();
  };
  const before = await readCase();
  assert.ok(before.missing_fields.includes("attachments"));
  assert.deepEqual(before.information_request_fields, ["attachments"]);
  await page.getByRole("button", { name: "Documents", exact: true }).click();
  const pdf = new URL("../../dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-A.pdf", import.meta.url);
  await page.getByLabel("Add supporting document").setInputFiles(fileURLToPath(pdf));
  await page.getByRole("button", { name: "Upload PDF" }).click();
  await page.getByText("Supporting document received.", { exact: true }).waitFor();
  await page.getByText("Clinical document 1", { exact: true }).waitFor();
  const after = await readCase();
  for (const key of ["id", "received_at", "due_at"]) {
    assert.ok(before[key]);
    assert.equal(after[key], before[key], key);
  }
  assert.equal(after.document_version, before.document_version + 1);
  assert.equal(after.documents.length, 1);
  assert.equal(after.documents[0].version, after.document_version);
  assert.ok(!after.missing_fields.includes("attachments"));
  assert.deepEqual(after.information_request_fields, []);
  await capture("supporting-document");
  await page.getByRole("button", { name: "Overview", exact: true }).click();
  await waitForHeading("Case overview");
  assert.equal(await page.getByText("Attachments", { exact: true }).count(), 0);
  assert.equal(await page.getByLabel("No supporting PDF attached").count(), 0);
  assert.equal(after.information_request_suggestions.some(item => item.kind === "administrative"), false);
  console.log("PASS: attachment request, upload, version increment and unchanged case, receipt and deadline.");

  await signIn(page, "nurse");
  await page.getByRole("button", { name: "Policy & evidence" }).waitFor();
  assert.equal(await page.getByRole("form", { name: "Intake corrections" }).count(), 0);
  await page.getByRole("button", { name: "Policy & evidence" }).click();
  await waitForHeading("Policy criteria");
  await page.getByRole("button", { name: "Copilot", exact: true }).click();
  await waitForHeading("PolicyLens Copilot");
  await page.getByRole("button", { name: "Close Copilot" }).click();
  assert.equal(await page.getByRole("heading", { name: "Reviewer decision", exact: true }).count(), 0);
  await capture("case-review");

  await waitForHeading("Nurse approval");
  assert.equal(await page.getByLabel("Outcome", { exact: true }).count(), 0);
  await signIn(page, "physician");
  await waitForHeading("Reviewer decision");
  const divider = page.getByRole("separator", { name: "Resize case panels" });
  await divider.waitFor();
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 844 });
  await divider.waitFor({ state: "hidden" });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize(desktop);
  await divider.waitFor();
  assert.equal(await page.getByRole("button", { name: "Reveal", exact: true }).count(), 0);
  await page.getByText("SYN-MEMBER-UI-01", { exact: true }).waitFor();

  await signIn(page, "other-provider");
  await page.getByRole("alert").getByText("This case is unavailable for the current account.").waitFor();
  assert.equal(await page.getByText("SYN-MEMBER-UI-01", { exact: true }).count(), 0);
  assert.equal(await page.getByRole("heading", { name: caseNumber, exact: true }).count(), 0);
  console.log("PASS: JSON intake, prioritized queue, case detail, reviewer roles, inline identifiers, and provider access boundary.");
} finally {
  await browser.close();
}
