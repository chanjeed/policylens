// Run only on a disposable local demo with POLICYLENS_DEMO_FAX_PREVIEW=1 and an OCR worker.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const ref = "FAX-" + randomUUID().slice(0, 8);
const browser = await chromium.launch();
try {
  const source = await browser.newPage();
  await source.setContent(`<style>
    body{color:#1b2946;font:18px/1.6 Arial;margin:60px}
    section{break-after:page} h1{border-top:6px solid #4c49cc;padding-top:22px}
    small{color:#46516c} strong{color:#3131a1}
  </style>
  <section><small>POLICYLENS &nbsp; / &nbsp; SYNTHETIC FAX &nbsp; / &nbsp; 1 of 2</small>
  <h1>Prior authorization request</h1>
  <p>Reference: ${ref}</p><p>Urgency: standard</p><p>Diagnosis codes: M54.50</p>
  <h2>Imaging request</h2><p>Service to authorize: <strong>SYN-SVC-001</strong></p>
  <p>Outpatient imaging of the lumbar spine.</p><hr><small>Training document only</small></section>
  <small>POLICYLENS &nbsp; / &nbsp; SYNTHETIC FAX &nbsp; / &nbsp; 2 of 2</small>
  <h1>Supporting records</h1><p>This is the second page of the training packet.</p>`);
  const buffer = await source.pdf({ format: "A4", printBackground: true });
  await source.close();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1040 }, deviceScaleFactor: process.env.POLICYLENS_BROWSER_EVIDENCE ? 2 : 1 });
  const errors = [];
  page.on("pageerror", error => errors.push(error.name));
  const click = name => page.getByRole("button", { name, exact: true }).click();
  const account = page.getByRole("combobox", { name: "Demo account" });
  const requests = [];
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (!path.includes("/documents/")) return;
    const endpoint = path.split("/documents/")[1].split("/").slice(1).join("/");
    // In development, React Strict Mode can abort and immediately repeat the same request.
    if (requests.at(-1) !== endpoint) requests.push(endpoint);
  });
  const controls = page.getByRole("button", { name: /^View field · / });
  const images = page.getByRole("img", { name: /^FAX field · / });
  const view = async title => {
    await click("View field · " + title);
    const image = page.getByRole("img", { name: "FAX field · " + title, exact: true });
    await image.waitFor();
    await image.evaluate(img => img.decode());
    assert(await image.evaluate(img => img.naturalWidth <= 512 && img.naturalHeight <= 96));
    assert.equal(await images.count(), 1);
    return image.getAttribute("src");
  };
  const evidence = async name => {
    if (process.env.POLICYLENS_BROWSER_EVIDENCE) {
      await page.screenshot({ path: process.env.POLICYLENS_BROWSER_EVIDENCE + "/" + name + ".png", fullPage: true });
    }
  };

  await page.goto(base.href);
  await account.selectOption("intake");
  await click("Open workbench");
  await click("New intake");
  assert.equal(await page.locator("#external-id").count(), 0);
  await page.locator("#provider-id").fill("provider-demo");
  await page.locator("#fax-file").setInputFiles({ name: "practice.pdf", mimeType: "application/pdf", buffer });
  await click("Submit request");
  await page.getByRole("link", { name: "View case" }).click();
  // The shared worker may still be processing higher-priority submissions.
  await page.getByText("Service identification required", { exact: true }).first().waitFor({ timeout: 300000 });
  const fields = page.getByRole("heading", { name: "Extracted submission fields" });
  await fields.waitFor();
  const review = page.getByRole("region", { name: "Intake review required" });
  const draft = page.getByRole("region", { name: "Information request draft" });
  await review.getByText("Service code", { exact: true }).waitFor();
  await review.getByText(/Applicable policy/).waitFor();
  await review.locator('[data-policy-check="missing_service"]').waitFor();
  await review.getByText(/No intake draft suggested/).waitFor();
  await click("View submission");
  await page.getByRole("heading", { name: "Case documents" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Preview FAX" }).count(), 0);
  await click("Overview");
  await click("Correct intake fields");
  assert(await fields.evaluate(heading => heading === document.activeElement));
  assert.equal(await draft.count(), 0);
  const correction = page.getByRole("form", { name: "Intake corrections" });
  assert.equal(await controls.count(), 3);
  assert.equal(await correction.getByRole("button", { name: /^View field · / }).count(), 3);
  assert.deepEqual(requests, []);
  await click("View field · Service code");
  await correction.getByRole("alert").filter({ hasText: /Ask a clinical reviewer/ }).waitFor();
  assert.equal(await images.count(), 0);
  const diagnosis = await view("Diagnosis codes");
  assert.match(diagnosis, /^blob:/);
  await view("Urgency");
  await page.waitForFunction(url => fetch(url).then(() => false, () => true), diagnosis);
  await click("Hide field · Urgency");
  assert.equal(await images.count(), 0);
  assert.deepEqual(requests, ["fax-fields/service_code", "fax-fields/diagnosis_codes", "fax-fields/urgency"]);
  assert.equal(await correction.locator("input, select").count(), 0);
  assert.match(await correction.innerText(), /\d+% confidence/);
  await click("Edit Service code");
  const service = correction.getByLabel("Service code", { exact: true });
  assert(await service.isVisible());
  assert.equal(await service.inputValue(), "");
  assert.equal(await correction.locator("input, select").count(), 1);
  assert.match(await correction.innerText(), /M54\.50/);
  await service.fill("SYN-SVC-001");
  await view("Diagnosis codes");
  if (process.env.POLICYLENS_BROWSER_EVIDENCE) {
    for (const [name, panel] of [["intake-active", correction], ["policy-check", review]]) {
      await panel.screenshot({ path: process.env.POLICYLENS_BROWSER_EVIDENCE + "/" + name + ".png",
        animations: "disabled", style: "nextjs-portal,.skip-link{display:none}" });
    }
  }
  await evidence("fax-overview");
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert(await images.isVisible());
  assert.equal(await service.inputValue(), "SYN-SVC-001");
  await evidence("fax-mobile");
  await page.setViewportSize({ width: 1440, height: 1040 });
  await click("Save changes");
  await page.getByText("Intake correction recorded.").waitFor();
  assert.equal(await correction.locator("input, select").count(), 0);
  await page.locator(".case-heading").getByText("SYN-SVC-001").waitFor();
  assert.equal(await images.count(), 0);
  assert.equal(await controls.count(), 3);
  await page.reload();
  await page.locator(".case-heading").getByText("SYN-SVC-001").waitFor();
  assert.equal(await images.count(), 0);
  await evidence("fax-corrected");
  assert.equal(await review.getByText("Service code", { exact: true }).count(), 0);
  assert.equal(await draft.count(), 0);
  await account.selectOption("nurse");
  await page.getByRole("button", { name: "Policy & evidence" }).waitFor();
  assert.equal(await controls.count(), 0);
  await click("Documents");
  await page.getByRole("link", { name: /Open masked PDF/ }).first().waitFor();
  assert.equal(await page.getByRole("button", { name: "Preview FAX" }).count(), 0);
  await account.selectOption("provider");
  await click("Overview");
  await page.locator(".case-heading").getByText("SYN-SVC-001").waitFor();
  await page.getByRole("heading", { name: "Case overview" }).waitFor();
  assert.equal(await review.count(), 0);
  assert.equal(await draft.count(), 0);
  assert.equal(await fields.count(), 0);
  assert.deepEqual(errors, []);
  console.log("PASS", ref, "field previews, unavailable field, layout, correction, reload and role change");
} finally {
  await browser.close();
}
