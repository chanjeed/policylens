import { signIn } from "./sign-in.mjs";
// Run against a disposable synthetic demo with the provider accounts enabled.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const ref = "PORTAL-" + randomUUID().slice(0, 8);
const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
if (evidence) await mkdir(evidence, { recursive: true });
const browser = await chromium.launch();

try {
  const page = await browser.newPage({
    baseURL: base.href, viewport: { width: 1280, height: 960 }, locale: "en-US", deviceScaleFactor: evidence ? 2 : 1,
  });
  const errors = [];
  const submissions = [];
  page.on("pageerror", error => errors.push(error.name));
  page.on("request", request => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/intakes/json") {
      submissions.push(request.postDataJSON());
    }
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const role = name => signIn(page, name);
  const field = label => page.getByLabel(label, { exact: true });
  const submit = () => button("Submit request").click();
  const open = () => button("New Authorization Request").click();
  const capture = async name => {
    if (evidence) await page.locator(".intake-panel").screenshot({
      path: evidence + "/" + name + ".png", animations: "disabled", style: "nextjs-portal{display:none}",
    });
  };

  await page.goto("/");
  await role("provider");
  await open();
  assert.equal(await button("Request form").getAttribute("aria-pressed"), "true");
  assert.equal(await page.locator("#provider-id, #portal-json, #portal-file").count(), 0);
  await submit();
  assert(await field("Member ID").evaluate(input => input.validity.valueMissing));
  await field("Member ID").fill(" SYN-PORTAL-001-" + ref + " ");
  await field("Plan ID").fill("TEST-PORTAL");
  await field("Service / Procedure").fill("SYN-SVC-001");
  await page.getByRole("option", { name: /SYN-SVC-001/ }).click();
  await page.getByLabel("Service date").fill("2027-01-06");
  await page.locator("#portal-urgency").selectOption("expedited");
  assert.equal(await page.locator("#external-id").count(), 0);
  const npi = page.getByLabel("Provider NPI");
  await npi.fill("12345");
  assert(await npi.evaluate(input => input.validity.patternMismatch));
  await npi.fill("1234567893");
  await field("Diagnosis codes").fill("M54.50, ,M54.16");
  await submit();
  await page.getByRole("alert").filter({ hasText: "diagnosis codes" }).waitFor();
  await field("Diagnosis codes").fill(" M54.50, M54.16 ");
  const pdf = await readFile(new URL("../../dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-A.pdf", import.meta.url));
  const file = { name: "clinical-note.pdf", mimeType: "application/pdf", buffer: pdf };
  const attachments = page.getByLabel("Supporting PDFs");
  await attachments.setInputFiles({ ...file, buffer: Buffer.from("not a PDF") });
  await submit();
  await page.getByRole("alert").filter({ hasText: "Choose a PDF" }).waitFor();
  await attachments.setInputFiles(Array.from({ length: 5 }, (_, i) => ({ ...file, name: i + ".pdf" })));
  await submit();
  await page.getByRole("alert").filter({ hasText: "at most four" }).waitFor();
  assert.equal(submissions.length, 0);
  await attachments.setInputFiles(file);
  assert.equal(await page.locator(".intake-panel [role=alert]").count(), 0);
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await capture("mobile");
  await page.setViewportSize({ width: 1280, height: 960 });
  const received = page.waitForResponse(r => new URL(r.url()).pathname === "/api/intakes/json");
  await submit();
  await button("Submit anyway").click();
  const response = await received;
  assert.equal(response.status(), 202);
  const original = await response.json();
  assert.equal(original.urgency, "expedited");
  assert.equal(Date.parse(original.due_at) - Date.parse(original.received_at), 72 * 3600000);
  assert.equal(submissions.length, 1);
  const { documents, ...fields } = submissions[0];
  assert.deepEqual(fields, {
    provider_npi: "1234567893", member_id: "SYN-PORTAL-001-" + ref, plan_id: "TEST-PORTAL", service_code: "SYN-SVC-001",
    service_date: "2027-01-06", diagnosis_codes: ["M54.50", "M54.16"], urgency: "expedited",
  });
  assert.equal(documents.length, 1);
  assert.equal(documents[0].filename, file.name);
  assert.ok(Buffer.from(documents[0].content_base64, "base64").equals(pdf));
  const receipt = page.getByRole("link", { name: "View case" });
  await receipt.waitFor();
  assert.equal(await receipt.getAttribute("href"), "/cases/" + original.id);
  await receipt.click();
  assert.match(original.case_number, /^PA-\d{7}$/);
  await page.getByRole("heading", { name: original.case_number, exact: true }).waitFor();
  await button("Withdraw request").click();
  await field("Reason for withdrawal").fill("   ");
  assert(await button("Confirm withdrawal").isDisabled());
  await button("Cancel").click();
  console.log("PASS form, validation, mobile layout, PDF transfer, receipt and deadline");

  await page.goto("/");
  await open();
  await button("Import JSON (test)").click();
  await field("Portal JSON file").setInputFiles({
    name: "retry.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(submissions[0])),
  });
  const retried = page.waitForResponse(r => new URL(r.url()).pathname === "/api/intakes/json");
  await submit();
  const retry = await (await retried).json();
  for (const key of ["id", "document_version", "received_at", "due_at"]) assert.equal(retry[key], original[key]);
  await receipt.click();
  await role("intake");
  await page.getByRole("heading", { name: "Extracted submission fields", exact: true }).waitFor();
  const path = "/api/cases/" + original.id;
  const detail = await (await page.request.get(path)).json();
  assert.equal(detail.documents.length, 1);
  assert.equal(detail.service_code, fields.service_code);
  const form = page.getByRole("form", { name: "Intake corrections" });
  const startEdit = name => form.getByRole("button", { name: "Edit " + name, exact: true }).click();
  const editors = form.locator("input, select");
  const edit = name => form.getByLabel(name, { exact: true });
  const save = form.getByRole("button", { name: "Save changes" });
  assert(await form.isVisible());
  assert.equal(await editors.count(), 0);
  assert(await save.isDisabled());
  assert.doesNotMatch(await form.innerText(), /SYN-PORTAL-001|2027-01-06/);
  await startEdit("Service code");
  assert.equal(await editors.count(), 1);
  assert.equal(await edit("Service code").inputValue(), "SYN-SVC-001");
  await startEdit("Diagnosis codes");
  assert.equal(await edit("Diagnosis codes").inputValue(), "M54.50, M54.16");
  await startEdit("Urgency");
  assert.equal(await form.getByRole("combobox").count(), 1);
  assert.equal(await edit("Urgency").inputValue(), "expedited");
  assert(await edit("Urgency").locator("option[value=standard]").isDisabled());
  for (const key of ["Member ID", "Service date"]) {
    await startEdit(key);
    assert.equal(await edit(key).inputValue(), "");
    assert.equal(await edit(key).evaluate(el => document.getElementById(el.getAttribute("aria-describedby")).textContent), "On file");
  }
  assert(await save.isDisabled());
  await edit("Diagnosis codes").fill("M54.50,M54.16");
  assert(await save.isDisabled());
  await edit("Diagnosis codes").fill("M54.50,,M54.16");
  assert(await save.isDisabled());
  await edit("Member ID").fill("SYN-TEST-CHANGE");
  await button("Discard changes").click();
  assert.equal(await editors.count(), 0);
  assert(await save.isDisabled());
  await startEdit("Member ID");
  assert.equal(await edit("Member ID").inputValue(), "");
  await startEdit("Diagnosis codes");
  assert.equal(await edit("Diagnosis codes").inputValue(), "M54.50, M54.16");
  await startEdit("Service code");
  await edit("Service code").fill("SYN-SVC-002");
  await edit("Diagnosis codes").fill("H25.9, H25.1");
  await edit("Member ID").fill("SYN-CANCELLED");
  await button("Cancel Member ID").click();
  assert.equal(await editors.count(), 2);
  assert.equal(await edit("Diagnosis codes").inputValue(), "H25.9, H25.1");
  assert(await save.isEnabled());
  const correctionPath = path + "/intake-fields";
  const attempts = [];
  page.on("request", req => {
    if (req.method() === "PATCH" && new URL(req.url()).pathname === correctionPath) attempts.push(req.postDataJSON());
  });
  const snapshot = async name => {
    if (evidence) await page.locator(".correction").screenshot({
      path: evidence + "/" + name + ".png", animations: "disabled", style: "nextjs-portal{display:none}",
    });
  };
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await snapshot("correction-mobile");
  await page.setViewportSize({ width: 1100, height: 940 });
  await snapshot("correction");
  await page.route("**" + correctionPath, route => route.fulfill({ status: 503, json: { detail: "database_unavailable" } }), { times: 1 });
  await save.click();
  await form.getByRole("alert").waitFor();
  assert.equal(await edit("Service code").inputValue(), "SYN-SVC-002");
  await save.click();
  await form.getByText("Intake correction recorded.").waitFor();
  const expected = { service_code: "SYN-SVC-002", diagnosis_codes: ["H25.9", "H25.1"] };
  assert.deepEqual(attempts, [expected, expected]);
  assert.equal(await editors.count(), 0);
  assert.match(await form.innerText(), /SYN-SVC-002/);
  assert(await save.isDisabled());
  await snapshot("correction-saved");
  await page.reload();
  await form.waitFor();
  assert.equal(await editors.count(), 0);
  await startEdit("Service code");
  await startEdit("Diagnosis codes");
  assert.equal(await edit("Service code").inputValue(), expected.service_code);
  assert.equal(await edit("Diagnosis codes").inputValue(), "H25.9, H25.1");
  const corrected = await (await page.request.get(path)).json();
  assert.equal(corrected.document_version, detail.document_version + 1);
  assert.equal(corrected.due_at, detail.due_at);
  assert.equal(corrected.fields.member_id.value, "[redacted]");
  assert.equal(corrected.fields.service_date.value, detail.fields.service_date.value);
  console.log("PASS prefilled fields, masks, discard, save failure, one multi-field edit and reload");
  await role("other-provider");
  await page.getByText("This case is unavailable for the current account.", { exact: true }).waitFor();
  assert.equal(await button("Withdraw request").count(), 0);
  assert.equal((await page.request.get(path)).status(), 404);
  assert.deepEqual(errors, []);
  console.log("PASS JSON import retry, one stored attachment, provider isolation");

  await page.goto("/");
  await open();
  await field("Member ID").fill("SYN-" + ref);
  await field("Plan ID").fill("TEST-PORTAL");
  await field("Service / Procedure").fill("SYN-SVC-002");
  await page.getByRole("option", { name: /SYN-SVC-002/ }).click();
  await field("Diagnosis codes").fill("M54.50");
  const minimal = page.waitForResponse(r => new URL(r.url()).pathname === "/api/intakes/json");
  await submit();
  await button("Submit anyway").click();
  const standard = await (await minimal).json();
  assert.equal(standard.urgency, "standard");
  assert.equal(Date.parse(standard.due_at) - Date.parse(standard.received_at), 168 * 3600000);
  const submitted = submissions.at(-1);
  assert.equal(submitted.external_id, undefined);
  assert.equal(submitted.service_date, undefined);
  assert.deepEqual(submitted.documents, []);
  assert.equal((await page.request.get("/api/cases/" + standard.id)).status(), 200);
  console.log("PASS standard request with optional fields and PDFs omitted");
  await receipt.click();
  for (const [id, intake] of [[standard.id, false], [original.id, true]]) {
    if (intake) {
      await role("intake");
      await page.goto("/cases/" + id);
    }
    await button("Withdraw request").click();
    const reason = field("Reason for withdrawal");
    const confirm = button("Confirm withdrawal");
    const checkbox = page.getByRole("dialog").getByRole("checkbox");
    assert(await confirm.isDisabled());
    await reason.fill("  Duplicate submission  ");
    if (intake) {
      assert(await confirm.isDisabled());
      await checkbox.check();
    } else {
      assert.equal(await checkbox.count(), 0);
    }
    const withdrawal = page.waitForResponse(r => new URL(r.url()).pathname === "/api/cases/" + id + "/withdraw");
    await confirm.click();
    const result = await withdrawal;
    assert(result.ok());
    assert.deepEqual(result.request().postDataJSON(), { reason: "Duplicate submission", requester_confirmed: intake });
    const badge = page.locator(".case-timing").getByText("Withdrawn", { exact: true });
    await badge.waitFor();
    await page.reload();
    await badge.waitFor();
    assert.equal(await button("Withdraw request").count(), 0);
    assert.equal(await button("Submit response").count(), 0);
  }
  assert.deepEqual(errors, []);
  console.log("PASS provider and intake withdrawal, confirmation and terminal status");
} finally {
  await browser.close();
}
