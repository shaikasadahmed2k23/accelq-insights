import { expect, test, type Page } from "@playwright/test";

import { login, noLoading, requirePassword } from "./helpers";

test.beforeAll(requirePassword);

type Problem = { page: string; kind: string; detail: string };

/** Console errors, CSP violations and failed same-origin requests while `path` loads and settles. */
async function problemsOn(page: Page, path: string): Promise<Problem[]> {
  const problems: Problem[] = [];
  const origin = new URL(page.url()).origin;
  const onConsole = (msg: { type: () => string; text: () => string }) => {
    if (msg.type() === "error" || /Content Security Policy/i.test(msg.text())) problems.push({ page: path, kind: "console", detail: msg.text() });
  };
  const onResponse = (res: { url: () => string; status: () => number }) => {
    if (res.url().startsWith(origin) && res.status() >= 400) problems.push({ page: path, kind: "http", detail: `${res.status()} ${res.url()}` });
  };
  const onFailed = (req: { url: () => string; failure: () => { errorText: string } | null }) => {
    const error = req.failure()?.errorText ?? "";
    // TanStack Query cancels in-flight requests when the filters change or the page unmounts.
    if (error.includes("ERR_ABORTED")) return;
    problems.push({ page: path, kind: "request", detail: `${req.url()} ${error}` });
  };
  page.on("console", onConsole);
  page.on("response", onResponse);
  page.on("requestfailed", onFailed);
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => console.error(`CSP violation: ${e.violatedDirective} ${e.blockedURI}`));
  });
  // A hard load of the deep link (the server must return the SPA for it).
  await page.goto(path);
  await expect(page.locator("main")).toBeVisible();
  await noLoading(page);
  await page.waitForLoadState("networkidle");
  page.off("console", onConsole);
  page.off("response", onResponse);
  page.off("requestfailed", onFailed);
  return problems;
}

test("every page loads by deep link with no console, CSP or asset errors", async ({ page }) => {
  await login(page, "/snapshot");
  const run = (await (await page.request.get("/api/runs?page_size=1")).json()) as { data: { items: { id: number }[] } };
  const user = (await (await page.request.get("/api/users/leaderboard?limit=1")).json()) as { data: { user_id: number }[] };
  const runId = run.data.items[0]?.id;
  const userId = user.data[0]?.user_id;
  expect(runId).toBeTruthy();
  expect(userId).toBeTruthy();

  const paths = [
    "/snapshot?range=90d",
    "/users?activity=execute",
    `/users/${userId}`,
    "/executions?range=7d&breakdown=environment",
    `/executions/runs/${runId}`,
    "/assets?assets_mode=monthly",
    "/flakiness?range=90d&flaky_by=hour_of_day",
    "/regression",
    "/settings#regression",
  ];
  const problems: Problem[] = [];
  for (const path of paths) problems.push(...(await problemsOn(page, path)));
  expect(problems).toEqual([]);
});
