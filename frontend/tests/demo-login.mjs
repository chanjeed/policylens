import assert from "node:assert/strict";
import { chromium } from "playwright";
import { signIn } from "./sign-in.mjs";

const base = new URL(process.env.POLICYLENS_UI_URL || "http://127.0.0.1:3000");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ baseURL: base.href });
  page.setDefaultTimeout(5000);
  let mode = "error";
  const events = [];
  let session = null;
  await page.route("**/api/**", route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/api/demo-usernames") {
      if (mode === "error") return route.fulfill({ status: 503, json: {} });
      return route.fulfill({ json: mode === "empty" ? [] : ["unavailable", "reviewer", "alternate"] });
    }
    if (path === "/api/demo-accounts") {
      events.push(session ? "directory" : "anonymous-directory");
      return route.fulfill({ json: [] });
    }
    if (path === "/api/session") {
      if (request.method() === "POST") {
        const body = request.postDataJSON();
        assert.deepEqual(Object.keys(body), ["username"]);
        if (body.username !== "unavailable") {
          events.push("login");
          session = { account: body.username, role: "nurse", capabilities: [] };
        }
      } else if (request.method() === "DELETE") {
        events.push("logout");
        session = null;
        return route.fulfill({ status: 204 });
      }
      return session ? route.fulfill({ json: session }) : route.fulfill({ status: 401, json: {} });
    }
    return route.fulfill({ json: { cases: [] } });
  });
  await page.goto("/");
  const submit = page.getByRole("button", { name: "Sign in" });
  const retry = page.getByRole("button", { name: "Retry" });
  await retry.waitFor();
  assert(await submit.isDisabled());
  mode = "empty";
  await retry.click();
  await page.getByText("No demo accounts available").waitFor({ state: "attached" });
  assert(await submit.isDisabled());
  mode = "active";
  await page.reload();
  await page.getByLabel("Username").selectOption("unavailable");
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByText("This demo account is unavailable.").waitFor();
  assert.deepEqual(events, []);
  await signIn(page, "reviewer");
  assert.equal(await page.locator(".session-user").innerText(), "reviewer");
  await signIn(page, "alternate");
  assert.equal(await page.locator(".session-user").innerText(), "alternate");
  assert.deepEqual(events.filter(item => item !== "directory"), ["login", "logout", "login"]);
  assert(events.includes("directory"));
  console.log("PASS username login, retry, empty list, directory privacy and account switching");
} finally {
  await browser.close();
}
