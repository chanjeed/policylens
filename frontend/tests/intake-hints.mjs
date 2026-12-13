// Exercise all intake hints without submitting a request.
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
if (evidence) await mkdir(evidence, { recursive: true });
const browser = await chromium.launch();
const errors = [];
const submissions = [];

async function open(account, mobile = false) {
  const page = await browser.newPage({
    baseURL: base.href, hasTouch: mobile, isMobile: mobile,
    viewport: mobile ? { width: 390, height: 844 } : { width: 1280, height: 980 },
  });
  page.setDefaultTimeout(10000);
  page.on("pageerror", error => errors.push(error.name));
  page.on("request", req => {
    const path = new URL(req.url()).pathname;
    if (req.method() === "POST" && /^\/api\/(intakes|fhir)\//.test(path)) submissions.push(path);
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const help = label => button("Help for " + label);
  const tip = page.getByRole("tooltip");
  const check = async (label, example) => {
    await tip.waitFor();
    assert.equal(await help(label).getAttribute("aria-describedby"), await tip.getAttribute("id"));
    assert((await tip.innerText()).includes(example), label);
    const bounds = await tip.boundingBox();
    const { width, height } = page.viewportSize();
    assert(bounds.x >= 0 && bounds.y >= 0 && bounds.x + bounds.width <= width && bounds.y + bounds.height <= height, label);
  };
  await page.goto("/");
  await page.getByRole("combobox", { name: "Demo account" }).selectOption(account);
  await button("Open workbench").click();
  await button(account === "provider" ? "New Authorization Request" : "New intake").click();
  return { page, button, help, tip, check };
}

try {
  const { page, help, tip, check } = await open("provider");
  const member = page.getByLabel("Member ID", { exact: true });
  await member.fill("SYN-MEMBER-004");
  await page.keyboard.press("Shift+Tab");
  await check("Member ID", "insurance card");
  await page.keyboard.press("Escape");
  await tip.waitFor({ state: "hidden" });
  await page.keyboard.press("Enter");
  await check("Member ID", "SYN-MEMBER-004");
  await page.keyboard.press("Tab");
  await tip.waitFor({ state: "hidden" });
  assert(await member.evaluate(el => el === document.activeElement));

  for (const [label, example] of Object.entries({
    "Member ID": "SYN-MEMBER-004", "Plan ID": "DEMO-HEALTH", "Service code": "SYN-SVC-001",
    "Service date": "2027", "Diagnosis codes": "M54.50", Urgency: "72 hours",
    "External request ID": "MRI-1044", "Supporting PDFs": "clinical-note.pdf",
  })) {
    await help(label).hover();
    await check(label, example);
    if (label === "Service code" && evidence) {
      await page.screenshot({ path: evidence + "/desktop.png", style: "nextjs-portal{display:none}" });
    }
    // Radix tracks the pointer path so the user can move onto the help text.
    await page.mouse.move(5, 5, { steps: 10 });
    await tip.waitFor({ state: "hidden" });
  }
  await help("Plan ID").click();
  await check("Plan ID", "DEMO-HEALTH");
  await member.click();
  await tip.waitFor({ state: "hidden" });
  assert.equal(await member.inputValue(), "SYN-MEMBER-004");
  console.log("PASS provider fields, hover, keyboard, click, dismissal and preserved input");

  const intake = await open("intake", true);
  for (const [tab, fields] of [
    ["FAX PDF", { "Scanned PDF": "fax-request.pdf", "External request ID": "MRI-1044", "Provider ID": "provider-demo", Urgency: "7 days" }],
    ["Portal JSON", { "Portal JSON file": "portal.json", "Or paste a JSON submission": "service_code", "Supporting PDFs": "40 MiB" }],
    ["Import FHIR Bundle (test)", { "FHIR Bundle file": "fhir-request.json", "Or paste a FHIR Bundle": "backend/tests/fhir-request.json" }],
  ]) {
    await intake.button(tab).tap();
    for (const [label, example] of Object.entries(fields)) {
      const trigger = intake.help(label);
      await trigger.tap();
      await intake.check(label, example);
      if (label === "Or paste a JSON submission") {
        const json = (await intake.tip.innerText()).split("Example").at(-1);
        assert.equal(JSON.parse(json).service_code, "SYN-SVC-001");
      }
      if (label === "Or paste a JSON submission" && evidence) {
        await intake.page.screenshot({ path: evidence + "/mobile.png", style: "nextjs-portal{display:none}" });
      }
      await trigger.tap();
      await intake.tip.waitFor({ state: "hidden" });
    }
    assert(await intake.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(submissions, []);
  console.log("PASS mobile FAX, portal and FHIR, tap to toggle, viewport bounds and no accidental submissions");
} finally {
  await browser.close();
}
