// Use a synthetic lumbar MRI case with both clinical records unresolved. No save or release.
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL);
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const id = process.env.POLICYLENS_DRAFT_CASE;
assert.match(id, /^[0-9a-f-]{36}$/);
const evidence = process.env.POLICYLENS_BROWSER_EVIDENCE;
if (evidence) await mkdir(evidence, { recursive: true });
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href, viewport: {width: 1360, height: 1020}, deviceScaleFactor: 2 });
  await page.goto("/");
  await page.getByRole("combobox", { name: "Demo account" }).selectOption("nurse");
  const button = name => page.getByRole("button", { name, exact: true });
  await button("Open workbench").click();
  await button("Request drafts").waitFor();
  await page.goto("/cases/" + id);
  const panel = page.getByRole("region", { name: "Information request draft" });
  const preview = panel.getByRole("region", { name: "Suggested message" });
  const note = panel.getByRole("checkbox", { name: /clinician request note/i });
  const summary = panel.getByRole("checkbox", { name: /conservative care summary/i });
  await note.waitFor();
  assert(await button("Generate AI draft").isDisabled());
  await note.check();
  await summary.check();
  const endpoint = "**/information-requests/compose";
  const generate = button("Generate AI draft");
  if (process.env.POLICYLENS_DRAFT_SIMULATION === "1") {
    // Check the client against delayed and stale responses without invoking the model.
    let finish;
    const hold = new Promise(resolve => { finish = resolve; });
    await page.route(endpoint, async route => {
      await hold;
      await route.fulfill({json: {source:"ai", message:"Obsolete selection"}});
    }, {times:1});
    await generate.click();
    await preview.getByText("Generating AI draft…").waitFor();
    assert(await button("Create draft").isDisabled());
    await summary.uncheck();
    const completed = page.waitForResponse(r => r.url().endsWith("/compose"));
    finish();
    await completed;
    await preview.getByText("Selected wording").waitFor();
    assert(!((await preview.innerText()).includes("Obsolete selection")));
    await page.route(endpoint, route => route.fulfill({status:409, json:{detail:"stale_suggestions"}}), {times:1});
    await generate.click();
    await preview.getByText("Suggestions changed").waitFor();
    assert(await button("Create draft").isDisabled());
    await summary.check();
    await page.route(endpoint, route => route.fulfill({json:{source:"template",message:"Verified template"}}), {times:1});
    await generate.click();
    await preview.getByText("Template draft").waitFor();
    await button("Create draft").click();
    assert.equal(await page.getByLabel("Message to provider").inputValue(), "Verified template");
    console.log("PASS pending selection change, stale rejection and template recovery");
  } else {
    const response = page.waitForResponse(r => r.url().endsWith("/information-requests/compose"), {timeout: 325000});
    await button("Generate AI draft").click();
    const result = await response;
    assert.equal(result.status(), 200);
    const {message, source} = await result.json();
    console.log("Preview source", source);
    await preview.getByText(source === "ai" ? "AI draft" : "Template draft", {exact:true}).waitFor();
    assert.equal(await preview.locator("p").first().innerText(), message);
    assert.match(message, /MRI/i);
    assert.match(message, /1\. .+\n+2\. /);
    assert.equal(message.match(/page number/gi)?.length, 1);
    assert(!message.includes("DEMO-HEALTH"));
    if (evidence) await panel.screenshot({ path: evidence + "/ai-draft.png", animations: "disabled", style: "nextjs-portal,.skip-link{display:none}" });
    await button("Create draft").click();
    const editor = page.getByLabel("Message to provider");
    assert.equal(await editor.inputValue(), message);
    assert(await button("Send information request").isDisabled());
    await editor.fill(message + " Thank you.");
    await button("Cancel").click();
    await note.check();
    assert.equal(await preview.getByText("AI draft", {exact:true}).count(), 0);
    assert(!(await preview.innerText()).includes("conservative care summary"));
    console.log("PASS two records, one message, editable preview, sign-off required and selection reset");
    assert.equal(source, "ai");
  }
} finally {
  await browser.close();
}
