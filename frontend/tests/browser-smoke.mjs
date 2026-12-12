import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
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
  const page = await browser.newPage();
  const waitForHeading = (name) => page.getByRole("heading", { name, exact: true }).waitFor();
  const account = () => page.getByRole("combobox", { name: "Demo account" });
  const capture = (name) => evidence && page.screenshot({ path: `${evidence}/${name}.png`, fullPage: true });

  await page.goto(base.href);
  await account().selectOption("intake");
  await page.getByRole("button", { name: "Open workbench" }).click();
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
  await page.getByRole("button", { name: "Submit request" }).click();
  const queuedCase = page.getByRole("link", { name: externalId, exact: true });
  await queuedCase.waitFor();
  const row = page.getByRole("row").filter({ has: queuedCase });
  await row.getByText("Expedited", { exact: true }).waitFor();
  await capture("review-queue");

  await queuedCase.click();
  await waitForHeading(externalId);
  await waitForHeading("Information request draft");
  await page.getByText("Correct an intake field", { exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Policy & evidence" }).count(), 0);
  assert.equal(await page.getByRole("heading", { name: "Reviewer decision", exact: true }).count(), 0);

  await account().selectOption("nurse");
  await page.getByRole("button", { name: "Policy & evidence" }).click();
  await waitForHeading("Policy criteria");
  await waitForHeading("Case copilot");
  assert.equal(await page.getByRole("heading", { name: "Reviewer decision", exact: true }).count(), 0);
  await capture("case-review");

  await account().selectOption("physician");
  await waitForHeading("Reviewer decision");
  await page.getByRole("button", { name: "Reveal", exact: true }).click();
  await page.getByText("SYN-MEMBER-UI-01", { exact: true }).waitFor();

  await account().selectOption("other-provider");
  await page.getByRole("alert").getByText("This case is unavailable for the current account.").waitFor();
  assert.equal(await page.getByText("SYN-MEMBER-UI-01", { exact: true }).count(), 0);
  assert.equal(await page.getByRole("heading", { name: externalId, exact: true }).count(), 0);
  console.log("PASS: JSON intake, prioritized queue, case detail, reviewer roles, identifier reveal, and provider access boundary.");
} finally {
  await browser.close();
}
