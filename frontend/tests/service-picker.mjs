import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, hasTouch: true });
  page.setDefaultTimeout(10000);
  const lookups = [];
  const submissions = [];
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/session") return route.fulfill({
      json: { role: "provider", account: "provider", capabilities: ["intake"] },
    });
    if (path === "/api/cases") return route.fulfill({ json: { cases: [] } });
    if (path === "/api/document-requirements") {
      const lookup = request.postDataJSON();
      lookups.push(lookup);
      return route.fulfill({ json: {
        status: "matched", policy_id: "TEST-" + lookup.service_code,
        title: "Example policy", version: "1", documents: [],
      } });
    }
    if (path === "/api/intakes/json") {
      submissions.push(request.postDataJSON());
      return route.fulfill({ status: 202, json: { id: "synthetic" } });
    }
    return route.fulfill({ status: 404 });
  });
  const button = name => page.getByRole("button", { name, exact: true });
  const field = name => page.getByLabel(name, { exact: true });
  const service = page.getByRole("combobox", { name: "Service / Procedure" });
  await page.goto("/");
  await button("New Authorization Request").click();
  await field("Member ID").fill("SYN-TEST");
  await field("Plan ID").fill("DEMO-HEALTH");
  await field("Diagnosis codes").fill("M54.50");

  await service.fill("lumbar");
  const lumbar = page.getByRole("option", { name: /Lumbar MRI/i });
  await lumbar.waitFor();
  assert.match(await lumbar.innerText(), /SYN-SVC-001/);
  await service.press("ArrowDown");
  await service.press("Enter");
  const first = page.getByText(/TEST-SYN-SVC-001/);
  await first.waitFor();
  assert.deepEqual(lookups, [{ plan_id: "DEMO-HEALTH", service_code: "SYN-SVC-001" }]);

  await service.fill("unknown procedure");
  await first.waitFor({ state: "hidden" });
  await button("Submit request").click();
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(submissions.length, 0);

  await page.setViewportSize({ width: 390, height: 844 });
  await service.fill("");
  await service.click();
  const manifest = JSON.parse(await readFile(new URL("../../dataset/synthetic_policies/policy_manifest.json", import.meta.url), "utf8"));
  const options = page.getByRole("listbox", { name: "Services" }).getByRole("option");
  assert.equal(await options.count(), manifest.length);
  for (const policy of manifest) {
    const name = policy.path.replace(/^.*_v\d+_/, "").replace(/\.pdf$/, "").replaceAll("_", " ");
    assert.equal(await options.filter({ hasText: policy.service_codes[0] }).filter({ hasText: name }).count(), 1);
  }
  await service.fill("svc-002");
  await page.getByRole("option", { name: /SYN-SVC-002/ }).tap();
  await page.getByText(/TEST-SYN-SVC-002/).waitFor();
  assert.deepEqual(lookups.map(item => item.service_code), ["SYN-SVC-001", "SYN-SVC-002"]);
  await button("Submit request").click();
  await page.getByRole("link", { name: "View case" }).waitFor();
  assert.deepEqual(submissions.map(item => item.service_code), ["SYN-SVC-002"]);
  assert(!("service_name" in submissions[0]));
  console.log("PASS service name and code search, keyboard selection, invalidation and submission");
} finally {
  await browser.close();
}
