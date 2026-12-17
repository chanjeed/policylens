// Synthetic case and session responses only. No live API or database required.
import { mockAccounts, switchMockAccount } from "./mock-accounts.mjs";
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.name));
  const button = name => page.getByRole("button", { name, exact: true });
  const notesTab = button("Reviewer Notes");
  const panel = page.getByRole("region", { name: "Reviewer Notes" });
  const draft = panel.getByLabel("New note");
  const submit = button("Add note");
  const notes = [];
  const entry = {
    id: "synthetic", document_version: 1, status: "needs_review",
    received_at: "2026-10-01T10:00:00Z", history: [],
  };
  let account = "nurse";
  let failLoad = true;
  let failSave = true;
  let allowReview = true;
  let requests = 0;
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/session" && request.method() === "POST") {
      account = request.postDataJSON().username;
      return route.fulfill({ status: 204 });
    }
    const role = account === "second-physician" ? "physician" : account;
    const reviewer = allowReview && ["physician", "nurse"].includes(role);
    if (path === "/api/session") return route.fulfill({ json: {
      account, role, capabilities: !reviewer ? [] : role === "physician" ? ["review_documents", "decide"] : ["review_documents"],
    } });
    if (path === "/api/cases/synthetic") return route.fulfill({ json: { ...entry, history: reviewer ? entry.history : [] } });
    assert.equal(path, "/api/cases/synthetic/reviewer-notes");
    requests++;
    assert(reviewer);
    if (request.method() === "GET") {
      if (failLoad) return route.fulfill({ status: 503 });
      return route.fulfill({ json: { notes } });
    }
    assert.equal(request.method(), "POST");
    const text = role === "nurse" ? "Check the referral.\nSee page 2." : "Referral verified.";
    assert.deepEqual(request.postDataJSON(), { text });
    if (failSave) return route.fulfill({ status: 503 });
    const created_at = `2026-10-01T11:0${notes.length}:00Z`;
    const note = { id: String(notes.length + 1), text, created_at, role, account };
    notes.push(note);
    entry.history.push({ event: "reviewer_note_add", outcome: "allowed", at: created_at, actor: account });
    return route.fulfill({ status: 201, json: note });
  });

  await mockAccounts(page);
  await page.goto("/cases/synthetic");
  await notesTab.click();
  await panel.getByRole("alert").waitFor();
  failLoad = false;
  await button("Retry").click();
  await panel.getByText("No notes yet.").waitFor();
  await draft.fill("   \n");
  assert(await submit.isDisabled());
  await draft.fill("a".repeat(2000));
  assert(await submit.isEnabled());
  await draft.fill("a".repeat(2001));
  assert(await submit.isDisabled());
  const text = "  Check the referral.\nSee page 2.  ";
  await draft.fill(text);
  await button("Documents").click();
  await notesTab.click();
  assert.equal(await draft.inputValue(), text);
  await submit.click();
  await panel.getByRole("alert").waitFor();
  assert.equal(await draft.inputValue(), text);
  failSave = false;
  await submit.click();
  await panel.getByText("Note added.").waitFor();
  assert.equal(await draft.inputValue(), "");
  await button("History").click();
  await page.getByText(/Reviewer note added/).waitFor();
  await notesTab.click();
  await draft.fill("Private unsaved draft");
  const switchAccount = next => switchMockAccount(page, next);
  await switchAccount("second-physician");
  await button("Record decision").waitFor();
  await notesTab.click();
  await panel.getByText("nurse · Nurse").waitFor();
  assert.equal(await draft.inputValue(), "");
  const reason = page.getByLabel("Reason", { exact: true });
  await reason.fill("Separate decision reason");
  await draft.fill("Referral verified.");
  await submit.click();
  await panel.getByText("Note added.").waitFor();
  assert.equal(await reason.inputValue(), "Separate decision reason");
  entry.status = "approved";
  await page.reload();
  await notesTab.click();
  await panel.getByText("second-physician · Physician").waitFor();
  assert.equal(await button("Record decision").count(), 0);
  await draft.fill("Unsaved follow-up");
  assert(await submit.isEnabled());
  assert.deepEqual(await panel.locator("li p").allTextContents(), [text.trim(), "Referral verified."]);
  assert.deepEqual(await panel.locator("time").allTextContents(), ["Oct 1, 2026, 11:00 AM UTC", "Oct 1, 2026, 11:01 AM UTC"]);
  assert.equal(await panel.getByRole("button").count(), 1);
  await page.setViewportSize({ width: 375, height: 812 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const before = requests;
  allowReview = false;
  for (const next of ["provider", "intake", "nurse"]) {
    await switchAccount(next);
    await page.getByRole("heading", { name: "Case overview" }).waitFor();
    assert.equal(await notesTab.count(), 0);
    assert.equal(await panel.count(), 0);
  }
  assert.equal(requests, before);
  assert.deepEqual(errors, []);
  console.log("PASS reviewer notes, validation, retry, attribution, history, decision independence and role isolation");
} finally {
  await browser.close();
}
