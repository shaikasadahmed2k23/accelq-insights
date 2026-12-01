import { expect, test, type Page } from "@playwright/test";

import { login, OUT, PASSWORD, requirePassword, toNumber, USERNAME } from "./helpers";

/** Wait until every card and chart has rendered real content (no skeletons, no spinner). */
async function settled(page: Page) {
  await expect(page.locator("[data-total-row]")).toBeVisible();
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await expect(page.locator(".recharts-surface")).toHaveCount(2);
  await expect(page.locator(".animate-shimmer")).toHaveCount(0);
  await expect(page.locator(".animate-spin")).toHaveCount(0);
  await page.mouse.move(0, 0);
}

test.beforeAll(requirePassword);

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  test("login page, wrong password, redirect back after sign-in", async ({ page }) => {
    await page.goto("/snapshot?range=7d");
    await expect(page).toHaveURL("/login?next=%2Fsnapshot%3Frange%3D7d");
    await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
    await page.screenshot({ path: `${OUT}/login.png` });

    await page.getByLabel("Username").fill(USERNAME);
    await page.getByLabel("Password").fill("definitely-wrong");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toHaveText("Incorrect username or password.");

    await page.getByLabel("Password").fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL("/snapshot?range=7d");
    await expect(page.getByRole("radio", { name: "7d" })).toHaveAttribute("aria-checked", "true");
  });
});

test("snapshot default and compare screenshots", async ({ page }) => {
  await login(page);
  // After sign-in: the pre-login 401 from /auth/me is expected.
  const errors: string[] = [];
  page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
  await settled(page);
  await expect(page.getByText("Demo data", { exact: true })).toBeVisible();
  await expect(page.getByText("Previous period", { exact: true })).toHaveCount(0);
  await page.screenshot({ path: `${OUT}/snapshot-default.png`, fullPage: true });

  await page.getByRole("switch", { name: "Compare to previous period" }).click();
  await expect(page).toHaveURL(/compare=true/);
  await settled(page);
  await expect(page.getByText("Previous period", { exact: true })).toBeVisible();
  await expect(page.locator(".series-current .recharts-line-curve")).toHaveCount(1);
  await expect(page.locator(".series-previous .recharts-line-curve")).toHaveCount(1);
  await page.screenshot({ path: `${OUT}/snapshot-compare.png`, fullPage: true });
  expect(errors).toEqual([]);
});

test("one project selected: screenshot, URL round-trip, row click", async ({ page }) => {
  await login(page);
  await settled(page);
  await page.getByRole("group", { name: "Filters" }).getByRole("button", { name: "Project" }).click();
  await page.getByRole("option", { name: "Payments Portal" }).click();
  await page.keyboard.press("Escape");
  await expect(page).toHaveURL(/project_ids=1(&|$)/);
  await settled(page);
  await expect(page.locator("table tbody tr:not([data-total-row])")).toHaveCount(1);
  await expect(page.getByRole("list", { name: "Active filters" })).toContainText("Payments Portal");
  await page.screenshot({ path: `${OUT}/snapshot-filtered.png`, fullPage: true });

  // Row click opens Executions for that project, keeping the filters.
  await page.getByRole("row", { name: /Payments Portal: open executions/ }).click();
  await expect(page).toHaveURL(/\/executions\?project_ids=1$/);
  await expect(page.getByRole("heading", { name: "Executions", level: 1 })).toBeVisible();
  await expect(page.locator("[data-kpi=runs]")).toBeVisible();
  // Filters persist when switching pages through the sidebar.
  await page.getByRole("link", { name: "Snapshot" }).click();
  await expect(page).toHaveURL(/\/snapshot\?project_ids=1$/);
});

test("filters round-trip through the URL across a reload", async ({ page }) => {
  await login(page);
  await settled(page);
  await page.getByRole("radio", { name: "90d" }).click();
  await page.getByRole("switch", { name: "Compare to previous period" }).click();
  await page.getByRole("group", { name: "Filters" }).getByRole("button", { name: "Environment" }).click();
  await page.getByRole("option", { name: "Staging", exact: true }).click();
  await page.keyboard.press("Escape");
  await page.getByRole("group", { name: "Filters" }).getByRole("button", { name: "Browser / OS" }).click();
  await page.getByPlaceholder("Search browser / os").fill("chrome");
  await page.getByRole("option", { name: "Chrome", exact: true }).click();
  await page.keyboard.press("Escape");

  await expect(page).toHaveURL(/range=90d/);
  const before = new URL(page.url()).search;
  expect(before).toContain("compare=true");
  expect(before).toContain("environments=staging");
  expect(before).toContain("browsers=Chrome"); // canonical browser names

  await page.reload();
  await settled(page);
  expect(new URL(page.url()).search).toBe(before);
  await expect(page.getByRole("radio", { name: "90d" })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("switch", { name: "Compare to previous period" })).toHaveAttribute("aria-checked", "true");
  const chips = page.getByRole("list", { name: "Active filters" });
  await expect(chips).toContainText("Staging");
  await expect(chips).toContainText("Chrome");
  await expect(page.getByText("Previous period", { exact: true })).toBeVisible();

  // Removing a chip updates the URL.
  await page.getByRole("button", { name: "Remove filter Staging" }).click();
  await expect(page).not.toHaveURL(/environments=/);
});

test("snapshot table Total row equals the sum of the project rows on screen", async ({ page }) => {
  await login(page);
  await settled(page);
  const rows = page.locator("table tbody tr:not([data-total-row])");
  const count = await rows.count();
  expect(count).toBeGreaterThan(1);

  const summed = [1, 3, 4, 5, 7].map(() => 0);
  const cols = [1, 3, 4, 5, 7]; // total runs, last-run pass / fail / not run, assets
  for (let r = 0; r < count; r++) {
    const cells = rows.nth(r).locator("td");
    for (const [i, col] of cols.entries()) summed[i] = (summed[i] ?? 0) + toNumber(await cells.nth(col).innerText());
  }
  const totalCells = page.locator("[data-total-row] td");
  const totals = await Promise.all(cols.map(async (col) => toNumber(await totalCells.nth(col).innerText())));
  expect(totals).toEqual(summed);

  // Sorting keeps the Total row pinned last.
  await page.locator("thead").getByRole("button", { name: "Project" }).click();
  await expect(page.locator("table tbody tr").last()).toHaveAttribute("data-total-row");
});
