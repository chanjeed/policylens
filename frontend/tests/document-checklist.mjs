// Use a disposable local demo with the synthetic policy catalog.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
if (evidence) await mkdir(evidence, { recursive: true });
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 1280, height: 1120 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  const lookups = [];
  const submissions = [];
  page.on("pageerror", error => errors.push(error.name));
  page.on("request", req => {
    const path = new URL(req.url()).pathname;
    if (path === "/api/document-requirements") lookups.push(req.postDataJSON());
    if (path === "/api/intakes/json") submissions.push(req.postDataJSON());
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const checklist = page.getByRole("region", { name: "Required documents" });
  const dialog = page.getByRole("dialog");
  const submit = () => button("Submit request").click();
  const field = name => page.getByLabel(name, { exact: true });
  async function chooseService(code) {
    await field("Service / Procedure").fill(code);
    await page.getByRole("option", { name: new RegExp(code) }).click();
  }
  const upload = page.locator("#portal-attachments");
  const selects = checklist.getByRole("combobox");
  const capture = async (name, target) => {
    if (evidence) await target.screenshot({
      path: evidence + "/" + name + ".png", animations: "disabled", style: "nextjs-portal{display:none}",
    });
  };
  async function start() {
    await button("New Authorization Request").click();
    await field("Member ID").fill("SYN-CHECK-" + randomUUID().slice(0, 8));
    await field("Diagnosis codes").fill("M54.50");
    await field("Plan ID").fill("DEMO-HEALTH");
    await chooseService("SYN-SVC-001");
  }
  async function send(name) {
    const received = page.waitForResponse(r => new URL(r.url()).pathname === "/api/intakes/json");
    await button(name).click();
    const result = await received;
    assert.equal(result.status(), 202);
    const item = await result.json();
    await page.getByRole("link", { name: "View case" }).waitFor();
    return item;
  }

  await page.goto("/");
  await page.getByRole("combobox", { name: "Demo account" }).selectOption("provider");
  await button("Open workbench").click();
  await start();
  await checklist.getByText("0 of 2 selected").waitFor();
  assert.equal(await selects.count(), 2);
  assert(await selects.first().isDisabled());
  assert.deepEqual(lookups.at(-1), { plan_id: "DEMO-HEALTH", service_code: "SYN-SVC-001" });
  await page.locator("#portal-urgency").selectOption("expedited");
  await submit();
  await dialog.getByText("conservative care summary", { exact: true }).waitFor();
  await button("Review documents").click();
  assert.equal(submissions.length, 0);
  assert.equal(await page.locator('input[name="service_code"]').inputValue(), "SYN-SVC-001");
  await submit();
  const empty = await send("Submit anyway");
  assert.equal(empty.status, "needs_review");
  assert.equal(Date.parse(empty.due_at) - Date.parse(empty.received_at), 72 * 3600_000);
  assert.deepEqual(submissions[0].documents, []);
  console.log("PASS lookup scope, cancel, explicit incomplete submission and expedited deadline");

  await start();
  await checklist.getByText("0 of 2 selected").waitFor();
  const buffer = await readFile(new URL("../../dataset/synthetic_policies/evaluation/attachments/CASE-SYN-001-A.pdf", import.meta.url));
  const file = { name: "clinical-note.pdf", mimeType: "application/pdf", buffer };
  await upload.setInputFiles(file);
  await selects.first().selectOption("1");
  await checklist.getByText("1 of 2 selected").waitFor();
  await capture("checklist", page.locator(".intake-panel"));
  await submit();
  await dialog.getByText("conservative care summary", { exact: true }).waitFor();
  assert.equal(await dialog.getByRole("listitem").count(), 1);
  assert.equal(submissions.length, 1);
  await capture("warning", dialog);
  await page.keyboard.press("Escape");
  await selects.last().selectOption("1");
  await checklist.getByText(/Pending verification/).waitFor();
  await chooseService("SYN-SVC-002");
  await checklist.getByText(/visual assessment report/i).waitFor();
  assert.equal(await selects.first().inputValue(), "");
  await chooseService("SYN-SVC-001");
  await checklist.getByText(/conservative care summary/i).waitFor();
  await selects.first().selectOption("1");
  await upload.setInputFiles({ ...file, name: "combined-records.pdf" });
  await checklist.getByText("0 of 2 selected").waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await selects.first().selectOption("1");
  await selects.last().selectOption("1");
  await checklist.getByText("2 of 2 selected").waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await capture("mobile", checklist);
  await send("Submit request");
  assert.equal(submissions[1].documents.length, 1);
  assert.deepEqual(Object.keys(submissions[1].documents[0]).sort(), ["content_base64", "filename"]);
  console.log("PASS one file for two records, partial list, service and file changes, mobile layout");

  await page.route("**/api/document-requirements", route => route.fulfill({ status: 503, body: "{}" }));
  await start();
  await checklist.getByText(/list is unavailable/).waitFor();
  await submit();
  await send("Submit anyway");
  assert.equal(submissions.length, 3);
  assert.deepEqual(errors, []);
  console.log("PASS unavailable checklist does not block intake");
} finally {
  await browser.close();
}
