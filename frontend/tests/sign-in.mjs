import assert from "node:assert/strict";

export async function signIn(page, username) {
  assert(["localhost", "127.0.0.1", "[::1]"].includes(new URL(page.url()).hostname));
  const logout = page.getByRole("button", { name: "Sign out", exact: true });
  const login = page.getByLabel("Username", { exact: true });
  await login.or(logout).waitFor();
  if (await logout.isVisible()) await logout.click();
  await login.selectOption(username);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await logout.waitFor();
}
