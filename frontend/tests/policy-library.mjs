import { signIn } from "./sign-in.mjs";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

// Use a disposable local database. This test creates one unpublished synthetic draft.
const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname));
const fixture = fileURLToPath(new URL("../../dataset/synthetic_policies/pdf/SYN-002_v1_Cataract_Extraction.pdf", import.meta.url));
const browser = await chromium.launch();

try {
  const page = await browser.newPage();
  const button = (name) => page.getByRole("button", { name, exact: true });
  const heading = (name) => page.getByRole("heading", { name, exact: true });
  await page.goto(base.href);
  await signIn(page, "systemadmin");
  await heading("Policy library").waitFor();
  assert.equal(await page.getByRole("link", { name: "Review queue" }).count(), 0);
  await page.getByLabel("Filter by source").selectOption("synthetic");
  await page.getByLabel("Find policy").fill("SYN-001");
  await page.getByRole("link", { name: "Lumbar MRI", exact: true }).first().click();
  await page.locator("iframe[title='Policy PDF']").waitFor();
  assert.equal(await button("Delete").count(), 0);
  await button("Extracted text").click();
  await page.getByText(/Lumbar MRI/i).last().waitFor();
  await button("Test search").click();
  await page.getByLabel("Search this version only").fill("lumbar");
  await button("Search").click();
  const mode = await page.getByText(/passages ·/).innerText({ timeout: 60000 });
  assert.match(mode, /^[1-4] passages/);
  await page.getByText("Search index ready for this version.").waitFor({ timeout: 90000 });
  await button("Search").click();
  await page.getByText(/Hybrid · saved index/).waitFor({ timeout: 30000 });
  console.log(mode);
  await page.goto(new URL("/policies", base).href);
  await page.setViewportSize({ width: 375, height: 820 });
  await page.locator("tbody tr").first().waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await button("Upload policy").click();
  await page.getByLabel("Source", { exact: true }).selectOption("synthetic");
  await page.getByLabel("PDF file").setInputFiles(fixture);
  await button("Upload PDF").click();
  await heading("Review draft").waitFor({ timeout: 360000 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  if (await button("Publish").count()) assert(await button("Publish").isDisabled());
  const pageField = page.getByLabel("PDF page", { exact: true }).first();
  const initialPage = await pageField.inputValue();
  await pageField.fill(initialPage === "1" ? "2" : "1");
  const link = page.getByRole("link", { name: /Verify this criterion/ }).first();
  assert((await link.getAttribute("href")).endsWith("#page=" + await pageField.inputValue()));
  console.log(await page.locator(".error-panel").count() ? "Manual input available" : "AI draft ready");
  await button("History").click();
  await page.getByText("Policy upload", { exact: true }).waitFor();
  const draft = page.url();
  page.once("dialog", dialog => dialog.dismiss());
  await button("Delete").click();
  assert.equal(page.url(), draft);
  page.once("dialog", dialog => dialog.accept());
  await button("Delete").click();
  await heading("Policy library").waitFor();
  assert.equal(await page.locator(`a[href="${new URL(draft).pathname}"]`).count(), 0);
  await signIn(page, "nurse");
  await heading("Review queue").waitFor();
  assert.equal(await page.getByRole("link", { name: "Policy library" }).count(), 0);
  console.log("Library preview, upload and role switching passed.");
} finally {
  await browser.close();
}
