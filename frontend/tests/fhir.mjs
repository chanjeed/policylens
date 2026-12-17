import { signIn } from "./sign-in.mjs";
// Run with synthetic data on a disposable PolicyLens demo.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const sample = new URL("../../backend/tests/fhir-request.json", import.meta.url);
const bundle = JSON.parse(await readFile(sample, "utf8"));
const ref = "FHIR-" + randomUUID().slice(0, 8);
bundle.identifier.value = "SUB-" + ref;
bundle.entry[0].resource.identifier[0].value = ref;
const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: { width: 1280, height: 960 }, deviceScaleFactor: 2 });
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", e => errors.push(e.name));
  const button = name => page.getByRole("button", { name, exact: true });
  const role = name => signIn(page, name);
  const fhir = button("Import FHIR Bundle (test)");
  const paste = page.getByLabel("Or paste a FHIR Bundle");
  const submit = button("Submit request");
  const receipt = page.getByRole("link", { name: "View case" });
  async function send() {
    const received = page.waitForResponse(r => new URL(r.url()).pathname === "/api/fhir/Claim/$submit");
    await submit.click();
    const response = await received;
    assert.equal(response.request().headers()["content-type"], "application/fhir+json");
    assert.equal(response.status(), 200);
    const claim = (await response.json()).entry[0].resource;
    assert.equal(claim.outcome, "queued");
    await receipt.waitFor();
    assert.equal(await receipt.getAttribute("href"), "/cases/" + claim.id);
    return claim.id;
  }

  await page.goto("/");
  await role("provider");
  await button("New Authorization Request").click();
  await button("Import JSON (test)").click();
  await page.locator("#portal-json").fill(JSON.stringify(bundle));
  await submit.click();
  await page.getByRole("alert").filter({ hasText: "Use Import FHIR" }).waitFor();
  page.once("dialog", dialog => dialog.accept());
  await fhir.click();
  await paste.fill('{"resourceType":"Patient"}');
  await submit.click();
  await page.getByRole("alert").filter({ hasText: "FHIR R4" }).waitFor();
  await page.getByLabel("FHIR Bundle file").setInputFiles({
    name: "fhir-request.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(bundle)),
  });
  await paste.fill("");
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize({ width: 1280, height: 960 });
  if (evidence) {
    await mkdir(evidence, { recursive: true });
    const panel = page.locator(".intake-panel");
    await panel.screenshot({ path: evidence + "/fhir.png", animations: "disabled", style: "nextjs-portal{display:none}" });
    const box = await panel.boundingBox();
    const marks = [];
    for (const target of [fhir, page.locator("#fhir-file"), submit]) {
      const b = await target.boundingBox();
      marks.push([b.x - box.x, b.y - box.y, b.width, b.height].map(Math.round));
    }
    console.log(JSON.stringify({ width: Math.round(box.width), height: Math.round(box.height), marks }));
  }
  const id = await send();
  await receipt.click();
  const detail = await (await page.request.get("/api/cases/" + id)).json();
  assert.match(detail.case_number, /^PA-\d{7}$/);
  await page.getByRole("heading", { name: detail.case_number, exact: true }).waitFor();
  assert.equal(detail.service_code, "SYN-SVC-001");
  assert.equal(detail.urgency, "expedited");
  assert.equal(Date.parse(detail.due_at) - Date.parse(detail.received_at), 72 * 3600000);
  console.log("PASS provider file, channel validation, mobile layout, receipt, service and deadline");

  await role("intake");
  await page.goto("/");
  await button("New intake").click();
  await fhir.click();
  await paste.fill(JSON.stringify(bundle));
  assert.equal(await send(), id);
  await role("nurse");
  await page.getByText(detail.case_number, { exact: true }).first().waitFor();
  assert.equal(await fhir.count(), 0);
  assert.deepEqual(errors, []);
  console.log("PASS coordinator paste, replay, nurse review queue");
} finally {
  await browser.close();
}
