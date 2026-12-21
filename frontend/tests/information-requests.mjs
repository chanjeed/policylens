import { signIn } from "./sign-in.mjs";
// Run on a disposable loopback demo with a live analysis worker.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
if (evidence) await mkdir(evidence, { recursive: true });
const browser = await chromium.launch();
const ref = "INFO-" + randomUUID().slice(0, 8);
try {
  const page = await browser.newPage({ viewport: { width: 1360, height: 1020 }, deviceScaleFactor: evidence ? 2 : 1 });
  const errors = [];
  page.on("pageerror", error => errors.push(error.name));
  const click = name => page.getByRole("button", { name, exact: true }).click();
  const account = name => signIn(page, name);
  const region = name => page.getByRole("region", { name, exact: true });
  const capture = async (name, target) => {
    if (!evidence) return;
    await page.evaluate(() => document.fonts.ready);
    await target.screenshot({ path: evidence + "/" + name + ".png", animations: "disabled", style: "nextjs-portal{display:none}" });
  };
  const openInbox = async (role, name) => {
    await page.goto(base.href);
    await account(role);
    const tab = page.getByRole("navigation", { name: "Workbench" }).getByRole("link", { name, exact: true });
    await tab.waitFor();
    if (role === "provider") await capture("provider-inbox", page.locator(".masthead"));
    await tab.click();
    await page.getByRole("heading", { name, exact: true }).waitFor();
    await page.getByRole("link", { name: caseNumber, exact: true }).click();
  };

  await page.goto(base.href);
  await account("intake");
  await click("New intake");
  await click("Portal JSON");
  await page.getByRole("textbox", { name: "Or paste a JSON submission" }).fill(JSON.stringify({
    external_id: ref, provider_id: "provider-demo", member_id: "SYN-MEMBER-UI-04",
    service_code: "TRAIN-SVC", plan_id: "RFI-TRAINING", diagnosis_codes: ["M54.50"],
  }));
  await click("Submit request");
  await page.getByRole("link", { name: "View case" }).click();
  const caseNumber = await page.getByRole("heading", { name: /^PA-\d{7}$/ }).innerText();
  const suggested = region("Suggested message");
  await suggested.getByText(/Example wording/).waitFor();
  await page.getByLabel("No supporting PDF attached").check();
  await suggested.getByText("Selected wording").waitFor();
  await capture("intake-choice", region("Information request draft"));
  await click("Create draft");
  assert.match(await page.getByLabel("Message to provider").inputValue(), /supporting records/);
  const url = new URL("/api" + new URL(page.url()).pathname, base).href;
  const detail = async () => {
    const response = await page.request.get(url);
    assert.equal(response.status(), 200);
    return response.json();
  };
  const before = await detail();
  await page.getByLabel("Message to provider").fill("Please attach the missing progress note.");
  await capture("compose-request", region("Information request draft"));
  await click("Save draft");
  await page.getByText(/Awaiting clinical sign-off/).waitFor();
  await capture("saved-request", region("Information request draft"));
  assert.equal(await page.getByRole("button", { name: "Send information request" }).count(), 0);
  await account("provider");
  await page.getByRole("heading", { name: "Case overview" }).waitFor();
  assert.equal(await page.getByRole("form", { name: "Intake corrections" }).count(), 0);
  assert.equal(await page.getByRole("heading", { name: "Extracted submission fields" }).count(), 0);
  const providerView = await detail();
  assert.deepEqual(providerView.information_requests, []);
  assert.deepEqual(providerView.information_request_suggestions, []);
  assert(!providerView.policy_diagnostic);
  assert.equal(await suggested.count(), 0);
  console.log("PASS private draft", ref);

  await openInbox("nurse", "Request drafts");
  await page.getByLabel("Message to provider").fill("Please submit the signed progress note for this visit.");
  await page.getByLabel(/I reviewed the message/).check();
  await capture("sign-off", region("Information request draft"));
  await click("Send information request");
  await region("Information request").getByText(/Awaiting the provider/).waitFor();
  assert.equal((await detail()).status, "pended_info");
  await account("physician");
  await page.getByText("SYN-MEMBER-UI-04", { exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Record decision" }).count(), 0);
  console.log("PASS clinical sign-off and waiting state");

  await openInbox("provider", "Provider inbox");
  await region("Information request").getByText(/signed progress note/).waitFor();
  await page.getByLabel("Response to reviewer").fill("The signed note is attached.");
  const pdf = new URL("../../dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-A.pdf", import.meta.url);
  await page.getByLabel(/Supporting PDF/).setInputFiles(fileURLToPath(pdf));
  await capture("reply", region("Information request"));
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize({ width: 1360, height: 1020 });
  await click("Submit response");
  await region("Provider response").waitFor();
  const after = await detail();
  for (const key of ["id", "received_at", "due_at"]) assert.equal(after[key], before[key]);
  assert.equal(after.document_version, before.document_version + 1);
  assert.equal(after.information_requests[0].pdf_received, true);
  assert(!after.documents);
  await page.reload();
  await click("History");
  await region("Request history").getByText("The signed note is attached.").waitFor();
  console.log("PASS response, version, unchanged deadlines and history");

  await account("physician");
  await page.getByRole("heading", { name: "Reviewer decision" }).waitFor();
  await click("Overview");
  // The shared worker may still be processing a higher-priority case.
  await page.getByRole("heading", { name: /^(AI recommendation|Manual review required)$/ }).waitFor({ timeout: 300000 });
  const analyzed = await detail();
  assert.equal(analyzed.status, "needs_review");
  assert.equal(analyzed.documents.length, 1);
  assert.equal(analyzed.documents[0].id, analyzed.information_requests[0].document_id);
  assert(analyzed.history.some(item => item.event === "analysis" && item.outcome === "completed"));
  await capture("rereview", region("Provider response"));
  await page.getByLabel("Outcome").selectOption("approved");
  await page.getByLabel("Reason", { exact: true }).fill("Synthetic exercise. Supporting records reviewed.");
  await click("Record decision");
  await click("Confirm approval");
  await page.getByRole("heading", { name: "Reviewer decision" }).waitFor({ state: "hidden" });
  assert.equal((await detail()).status, "approved");
  await page.goto(base.href);
  await account("intake");
  await click("New intake");
  await click("Portal JSON");
  await page.getByRole("textbox", { name: "Or paste a JSON submission" }).fill(JSON.stringify({
    external_id: ref + "-direct", provider_id: "provider-demo", member_id: "SYN-MEMBER-UI-05",
    service_code: "SYN-SVC-001", plan_id: "DEMO-HEALTH", diagnosis_codes: ["M54.50"],
  }));
  await click("Submit request");
  await page.getByRole("link", { name: "View case" }).click();
  await region("Information request draft").waitFor();
  await account("physician");
  await page.getByText("SYN-MEMBER-UI-05", { exact: true }).waitFor();
  const request = region("Information request draft");
  await request.getByText(/Policy template/).first().waitFor();
  const choices = request.locator('input[name="suggestion"]');
  const total = await choices.count();
  await request.getByText(`0 of ${total} selected`, { exact: true }).waitFor();
  await choices.nth(1).check();
  await request.getByText(`1 of ${total} selected`, { exact: true }).waitFor();
  await suggested.getByText("Selected wording").waitFor();
  const wording = await suggested.locator("p").first().innerText();
  await capture("direct-choice", request);
  await click("Create draft");
  const message = page.getByLabel("Message to provider");
  assert.match(await message.inputValue(), /clinician request note as a PDF/);
  assert.equal(await message.inputValue(), wording);
  await capture("direct-compose", request);
  const confirm = page.getByLabel(/I reviewed the message/);
  await confirm.check();
  await message.fill((await message.inputValue()) + " Thank you.");
  assert(!(await confirm.isChecked()));
  assert(await page.getByRole("button", { name: "Send information request" }).isDisabled());
  await confirm.check();
  await click("Send information request");
  await region("Information request").getByText(/Awaiting the provider/).waitFor();
  console.log("PASS direct physician release, policy suggestion and renewed confirmation");
  assert.deepEqual(errors, []);
  console.log("PASS live worker, human re-review and decision on the updated version");
} finally {
  await browser.close();
}
