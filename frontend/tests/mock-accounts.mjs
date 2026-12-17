export { signIn as switchMockAccount } from "./sign-in.mjs";

export async function mockAccounts(page) {
  let signedOut = false;
  await page.route("**/api/session", route => {
    const method = route.request().method();
    if (method === "DELETE") {
      signedOut = true;
      return route.fulfill({ status: 204 });
    }
    if (method === "POST") signedOut = false;
    if (signedOut) return route.fulfill({ status: 401, json: {} });
    return route.fallback();
  });
  const accounts = [
    { id: "intake", label: "Intake coordinator" },
    { id: "nurse", label: "Nurse reviewer" },
    { id: "physician", label: "Physician reviewer" },
    { id: "second-physician", label: "Second physician" },
    { id: "provider", label: "Provider" },
  ];
  await page.route("**/api/demo-usernames", route => route.fulfill({ json: accounts.map(item => item.id) }));
  await page.route("**/api/demo-accounts", route => route.fulfill({ json: accounts }));
}
