import { expect, test, type Page } from "@playwright/test";

import { login, noLoading, OUT, requirePassword, toNumber } from "./helpers";

test.beforeAll(requirePassword);

async function usersSettled(page: Page) {
  await expect(page.locator("[data-kpi=mau]")).toBeVisible();
  await expect(page.getByTestId("heatmap-total")).toBeVisible();
  await expect(page.getByTestId("dormant-count")).toHaveAttribute("data-count", /\d+/);
  await expect(page.locator(".recharts-line:not(.series-partial) .recharts-line-curve").first()).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
}

/** Sum of the heatmap cells on screen == the activity count for the selected type. */
async function expectHeatmapReconciles(page: Page) {
  const cells = await page.locator("table[aria-label='Activity count per user and project'] [data-count]").evaluateAll((els) =>
    els.reduce((sum, el) => sum + Number(el.getAttribute("data-count")), 0),
  );
  const total = Number(await page.getByTestId("heatmap-total").getAttribute("data-total"));
  expect(total).toBeGreaterThan(0);
  expect(cells).toBe(total);
  expect(toNumber(await page.getByTestId("heatmap-total").innerText())).toBe(total);
  return total;
}

test("users: screenshot; licence numerator == MAU; heatmap cells == activity count", async ({ page }) => {
  await login(page, "/users");
  const errors: string[] = [];
  page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
  await usersSettled(page);
  const mau = Number(await page.locator("[data-kpi=mau]").getAttribute("data-value"));
  const licence = page.locator("[data-kpi=licence]");
  expect(Number(await licence.getAttribute("data-numerator"))).toBe(mau);
  expect(toNumber((await licence.innerText()).split("of")[0] ?? "")).toBe(mau);
  await expect(licence).toContainText(`of ${await licence.getAttribute("data-denominator")}`);
  await expectHeatmapReconciles(page);
  await expect(page.getByText("Demo data")).toBeVisible();
  await expect(page.getByTestId("unconfirmed-banner")).toHaveCount(0); // demo: the pill is enough
  await page.screenshot({ path: `${OUT}/users-default.png`, fullPage: true });
  expect(errors).toEqual([]);
});

test("users: activity type control updates the heatmap and the URL, and reloads", async ({ page }) => {
  await login(page, "/users");
  await usersSettled(page);
  const all = await expectHeatmapReconciles(page);
  await page.getByRole("radio", { name: "Execute" }).click();
  await expect(page).toHaveURL(/activity=execute/);
  await expect(page.getByTestId("heatmap-total")).toContainText("execute events");
  await usersSettled(page);
  const execute = await expectHeatmapReconciles(page);
  expect(execute).toBeLessThan(all);
  await page.getByText("Activity by user and project").scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${OUT}/users-heatmap-execute.png`, fullPage: true });
  await page.reload();
  await usersSettled(page);
  await expect(page.getByRole("radio", { name: "Execute" })).toHaveAttribute("aria-checked", "true");
  expect(await expectHeatmapReconciles(page)).toBe(execute);
});

test("users: a heatmap cell opens the user drill-down for that project", async ({ page }) => {
  await login(page, "/users");
  await usersSettled(page);
  const cell = page.locator("table[aria-label='Activity count per user and project'] button[data-count]").first();
  const userId = await cell.getAttribute("data-row");
  const projectId = await cell.getAttribute("data-col");
  await cell.hover();
  await expect(page.getByRole("tooltip")).toContainText("activities");
  await cell.click();
  await expect(page).toHaveURL(new RegExp(`/users/${userId}\\?.*project_ids=${projectId}`));
  await expect(page.getByTestId("user-name")).toBeVisible();
  await expect(page.getByText("Triggered runs are derived from execute activity events")).toBeVisible();
  await expect(page.getByRole("list", { name: "Active filters" })).toBeVisible();
  await expect(page.locator(".recharts-bar-rectangle path").first()).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
  await page.screenshot({ path: `${OUT}/user-detail.png`, fullPage: true });

  const before = page.url();
  await page.reload();
  await expect(page.getByTestId("user-name")).toBeVisible();
  expect(page.url()).toBe(before);
  // Runs link into Executions with the job filter.
  const job = page.getByRole("table", { name: /runs this user triggered/ }).getByRole("link").first();
  await job.click();
  await expect(page).toHaveURL(/\/executions\?.*job_ids=\d+/);
});

test("users: the dormant N control and the Never active toggle change the list, and reload", async ({ page }) => {
  await login(page, "/users");
  await usersSettled(page);
  const at30 = Number(await page.getByTestId("dormant-count").getAttribute("data-count"));
  const field = page.getByLabel("Inactive for");
  // A longer window leaves out users who were active 30-60 days ago.
  await field.fill("60");
  await field.press("Enter");
  await expect(page).toHaveURL(/dormant_days=60/);
  await expect(page.getByTestId("dormant-count")).not.toHaveAttribute("data-count", String(at30));
  const at60 = Number(await page.getByTestId("dormant-count").getAttribute("data-count"));
  expect(at60).toBeLessThan(at30);
  // The KPI uses the same N.
  await expect(page.locator("[data-kpi=dormant]")).toHaveText(String(at60));

  await page.getByRole("switch", { name: "Never active" }).click();
  await expect(page).toHaveURL(/never_active=true/);
  await expect(page.getByTestId("dormant-count")).not.toHaveAttribute("data-count", String(at60));
  const rows = page.getByRole("table", { name: /Users with no activity/ }).locator("tbody tr");
  await expect(rows.first()).toContainText("Never");
  await page.reload();
  await usersSettled(page);
  await expect(page.getByLabel("Inactive for")).toHaveValue("60");
  await expect(page.getByRole("switch", { name: "Never active" })).toHaveAttribute("aria-checked", "true");
});

async function assetsSettled(page: Page) {
  await expect(page.locator("[data-kpi=total]")).toBeVisible();
  await expect(page.getByTestId("stale-total")).toBeVisible();
  await expect(page.getByTestId("reuse-overall")).toBeVisible();
  await expect(page.locator(".recharts-surface").first()).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
}

async function expectStaleReconciles(page: Page) {
  const kpi = Number(await page.locator("[data-kpi=stale]").getAttribute("data-value"));
  const table = Number(await page.getByTestId("stale-total").getAttribute("data-total"));
  expect(kpi).toBeGreaterThan(0);
  expect(table).toBe(kpi);
  expect(toNumber(await page.locator("[data-kpi=stale]").innerText())).toBe(kpi);
  return kpi;
}

test("assets: screenshot; total == type split == last cumulative point; stale KPI == table", async ({ page }) => {
  await login(page, "/assets");
  const errors: string[] = [];
  page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
  await assetsSettled(page);
  const total = Number(await page.locator("[data-kpi=total]").getAttribute("data-value"));
  const split = await page.getByTestId("total-split").locator("[data-type-count]").evaluateAll((els) =>
    els.map((el) => Number(el.getAttribute("data-type-count"))),
  );
  expect(split).toHaveLength(4);
  expect(split.reduce((a, b) => a + b, 0)).toBe(total);
  expect(Number(await page.getByTestId("cumulative-last").getAttribute("data-total"))).toBe(total);
  await expectStaleReconciles(page);
  await expect(page.getByTestId("self-healing-note")).toBeVisible();
  await page.screenshot({ path: `${OUT}/assets-default.png`, fullPage: true });
  expect(errors).toEqual([]);
});

test("assets: mode toggle and stale N control update the URL and reload to the same state", async ({ page }) => {
  await login(page, "/assets");
  await assetsSettled(page);
  await page.getByRole("radio", { name: "Per month" }).click();
  await expect(page).toHaveURL(/assets_mode=monthly/);
  await expect(page.getByText(/created in the range/)).toBeVisible();
  await expect(page.locator(".recharts-bar-rectangle path").first()).toBeVisible();
  await assetsSettled(page);
  await page.screenshot({ path: `${OUT}/assets-monthly.png`, fullPage: true });

  const before = await expectStaleReconciles(page);
  const field = page.getByLabel("Stale after");
  await field.fill("90");
  await field.press("Enter");
  await expect(page).toHaveURL(/stale_days=90/);
  await expect(page.locator("[data-kpi=stale]")).not.toHaveAttribute("data-value", String(before));
  await assetsSettled(page);
  const at90 = await expectStaleReconciles(page);
  expect(at90).toBeLessThan(before);
  await expect(page.getByText("Not executed in 90 days")).toBeVisible();

  await page.getByRole("button", { name: "Next" }).click();
  await expect(page).toHaveURL(/stale_page=2/);
  await page.reload();
  await assetsSettled(page);
  await expect(page.getByRole("radio", { name: "Per month" })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByLabel("Stale after")).toHaveValue("90");
  await expect(page.getByText(/^26–50 of/)).toBeVisible();
  expect(await expectStaleReconciles(page)).toBe(at90);
});
