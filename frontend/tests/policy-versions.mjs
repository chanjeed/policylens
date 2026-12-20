import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(8000);
  const button = name => page.getByRole("button", { name, exact: true });
  const rule = { id: "C1", text: "Old rule", page: 1, supporting_pages: [], required_documents: [], any_of: [] };
  const old = {
    id: "old", status: "published", filename: "old.pdf", revision: 1, history: [], pages: ["Old rule"], index_status: "ready",
    definition: { source: "synthetic", plan_id: "PLAN", policy_id: "MRI", version: "1", title: "MRI policy",
      effective_date: "2025-01-01", service_codes: ["MRI"], service_type: "", scope: "", limitations: "", criteria: [rule] },
  };
  const draft = {
    ...old, id: "new", base_edition_id: "old", status: "draft", filename: "new.pdf", pages: ["New rule"],
    definition: { ...old.definition, version: "2", effective_date: "2026-01-01", criteria: [{ ...rule, text: "New rule" }] },
  };
  let upload;
  let copied;
  await page.route("**/api/**", route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/api/session") return route.fulfill({ json: { account: "systemadmin", role: "systemadmin", capabilities: ["manage_policies"] } });
    if (path.endsWith("/pdf")) return route.fulfill({ status: 204 });
    if (path === "/api/policies/new/copy") {
      assert.equal(req.method(), "POST");
      assert.deepEqual(req.postDataJSON(), { revision: draft.revision });
      copied = { ...draft, id: "copy", status: "draft", revision: 1, base_edition_id: draft.id,
        definition: { ...draft.definition, version: "v3", effective_date: "" } };
      return route.fulfill({ status: 201, json: copied });
    }
    if (path === "/api/policies/copy") {
      if (req.method() === "PUT") {
        copied.definition = req.postDataJSON().definition;
        copied.revision++;
      }
      return route.fulfill({ json: copied });
    }
    if (path === "/api/policies" && req.method() === "POST") {
      upload = req.postDataBuffer().toString();
      return route.fulfill({ status: 202, json: draft });
    }
    if (path === "/api/policies") return route.fulfill({ json: { policies: [old, draft] } });
    if (path === "/api/policies/new" && req.method() === "PUT") {
      draft.definition = req.postDataJSON().definition;
      draft.revision++;
    }
    if (path === "/api/policies/new/publish") {
      draft.status = "published";
      draft.revision++;
    }
    return route.fulfill({ json: path === "/api/policies/old" ? old : draft });
  });
  await page.goto(new URL("/policies/old", base).href);
  await button("Upload new version").click();
  await page.getByLabel("PDF file").setInputFiles({ name: "new.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF") });
  await button("Upload PDF").click();
  await page.getByRole("heading", { name: "Review draft" }).waitFor();
  assert.match(upload, /name="base_edition_id"\r\n\r\nold/);
  assert.match(upload, /name="source"\r\n\r\nsynthetic/);
  for (const name of ["Plan ID", "Policy ID"]) assert.equal(await page.getByLabel(name, { exact: true }).isEditable(), false);
  assert(await page.locator('select[name="source"]').isDisabled());
  const version = page.getByLabel("Version", { exact: true });
  assert.equal(await version.inputValue(), "2");
  await version.fill("v2");
  await page.getByText("Compare versions", { exact: true }).click();
  await page.getByText("Save the draft to include your latest edits.").waitFor();
  await button("Save draft").click();
  await page.getByText("Draft saved", { exact: true }).first().waitFor();
  assert.equal(draft.definition.source, old.definition.source);
  await page.getByText("Compare versions", { exact: true }).click();
  await page.getByText("C1 · Changed", { exact: true }).waitFor();
  await page.getByText("Saved draft v2", { exact: true }).waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.getByRole("checkbox", { name: /I checked the full PDF/ }).check();
  await button("Publish").click();
  await button("Retire").waitFor();
  await page.getByText("Version history (2)", { exact: true }).click();
  await page.getByRole("link", { name: "Version 1", exact: true }).waitFor();
  await button("Edit as new version").click();
  await page.getByRole("heading", { name: "Review draft" }).waitFor();
  assert.equal(await button("Edit as new version").count(), 0);
  assert.equal(await version.inputValue(), "v3");
  assert(await page.locator('select[name="source"]').isDisabled());
  assert.equal(await page.getByLabel("Criterion text").inputValue(), "New rule");
  assert.equal(await page.getByLabel("Effective date").inputValue(), "");
  assert(await button("Publish").isDisabled());
  await page.getByLabel("Effective date").fill("2027-01-01");
  await page.getByLabel("Criterion text").fill("Corrected rule");
  await button("Save draft").click();
  await page.getByRole("checkbox", { name: /I checked the full PDF/ }).waitFor();
  await page.getByText("Compare versions", { exact: true }).click();
  assert.equal(await page.getByLabel("Compare against").inputValue(), "new");
  await page.locator("details p").filter({ hasText: "Corrected rule" }).waitFor();
  assert.equal(draft.definition.criteria[0].text, "New rule");
  assert.equal(copied.definition.source, old.definition.source);
  console.log("Policy version upload, comparison, publication and history passed.");
} finally {
  await browser.close();
}
