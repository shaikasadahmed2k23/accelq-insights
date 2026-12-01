import { expect, test, type Page } from "@playwright/test";

import { login, noLoading, OUT, requirePassword, toNumber } from "./helpers";

test.beforeAll(requirePassword);

async function flakinessSettled(page: Page) {
  await expect(page.locator("[data-kpi=flaky]")).toBeVisible();
  await expect(page.getByRole("table", { name: /Most flaky tests/ })).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
}

/** Flaky tests KPI == confident rows in the top-20 table (when it fits) == sum of per-project counts. */
async function expectFlakyReconciles(page: Page) {
  const kpi = toNumber(await page.locator("[data-kpi=flaky]").innerText());
  const confidentRows = await page.locator("[data-flaky-row]:not([data-low-confidence])").count();
  const perProject = await page.locator("[data-project-flaky]").evaluateAll((els) =>
    els.reduce((sum, el) => sum + Number(el.getAttribute("data-project-flaky")), 0),
  );
  const totalRow = Number(await page.locator("[data-total-flaky]").getAttribute("data-total-flaky"));
  if (kpi <= 20) expect(confidentRows).toBe(kpi);
  else expect(confidentRows).toBe(20);
  expect([perProject, totalRow]).toEqual([kpi, kpi]);
  return kpi;
}

test("flakiness: screenshots, reconciliation and the hour-of-day view", async ({ page }) => {
  await login(page, "/flakiness");
  const errors: string[] = [];
  page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
  await flakinessSettled(page);
  const kpi = await expectFlakyReconciles(page);
  expect(kpi).toBeGreaterThan(0);
  await expect(page.getByTestId("outage-excluded")).toContainText("outage runs excluded");
  await expect(page.getByText("Using Settings defaults")).toBeVisible();

  // The definition is visible on screen, not hidden in code.
  await page.getByRole("button", { name: "How flakiness is calculated" }).click();
  await expect(page.getByRole("heading", { name: "How flakiness is calculated" })).toBeVisible();
  await expect(page.getByText(/Low confidence\./)).toBeVisible();
  await page.keyboard.press("Escape");

  await page.screenshot({ path: `${OUT}/flakiness-default.png`, fullPage: true });

  await page.getByRole("radio", { name: "Hour of day" }).click();
  await expect(page).toHaveURL(/flaky_by=hour_of_day/);
  await expect(page.getByTestId("hour-chart").locator(".recharts-bar-rectangle path").first()).toBeVisible();
  await expect(page.getByText(/Hours in your local time/)).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
  await page.screenshot({ path: `${OUT}/flakiness-dimension-hour.png`, fullPage: true });

  await page.reload();
  await flakinessSettled(page);
  await expect(page.getByRole("radio", { name: "Hour of day" })).toHaveAttribute("aria-checked", "true");
  expect(errors).toEqual([]);
});

test("flakiness: a control updates the URL and the results; reset restores the defaults", async ({ page }) => {
  await login(page, "/flakiness");
  await flakinessSettled(page);
  const before = toNumber(await page.locator("[data-kpi=flaky]").innerText());
  const threshold = page.getByLabel("Flakiness threshold");
  const defaultValue = await threshold.inputValue();

  await threshold.fill("60");
  await threshold.press("Enter");
  await expect(page).toHaveURL(/threshold_pct=60/);
  await flakinessSettled(page);
  await expect(page.locator("[data-kpi=flaky]")).not.toHaveText(String(before));
  const after = toNumber(await page.locator("[data-kpi=flaky]").innerText());
  expect(after).toBeLessThan(before);
  await expectFlakyReconciles(page);

  // Invalid input is flagged inline and never reaches the URL.
  const minRuns = page.getByLabel("Min runs");
  await minRuns.fill("1");
  await minRuns.press("Enter");
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(page).not.toHaveURL(/min_runs=/);
  await minRuns.press("Escape");

  await page.getByRole("button", { name: "Reset to defaults" }).click();
  await expect(page).not.toHaveURL(/threshold_pct=/);
  await flakinessSettled(page);
  await expect(threshold).toHaveValue(defaultValue);
  await expect(page.locator("[data-kpi=flaky]")).toHaveText(String(before));
});

test("flakiness: clicking a timeline square opens that run", async ({ page }) => {
  await login(page, "/flakiness");
  await flakinessSettled(page);
  const square = page.locator("[data-run-id]").first();
  const runId = await square.getAttribute("data-run-id");
  expect(runId).toBeTruthy();
  await square.hover();
  await expect(page.getByRole("tooltip")).toContainText(/Pass|Fail|Not run|Skipped/);
  await square.click();
  await expect(page).toHaveURL(new RegExp(`/executions/runs/${runId}\\b`));
  await expect(page.getByRole("heading", { level: 2 }).first()).toBeVisible();
  await expect(page.getByText(/ACCELQ run/)).toBeVisible();
});

async function regressionSettled(page: Page) {
  await expect(page.locator("[data-kpi=latest]")).toBeVisible();
  await expect(page.getByTestId("trend-newest")).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
}

test("regression: screenshot; latest duration == newest point on the trend", async ({ page }) => {
  await login(page, "/regression");
  await regressionSettled(page);
  const latest = await page.locator("[data-kpi=latest]").getAttribute("data-seconds");
  const newest = await page.getByTestId("trend-newest").getAttribute("data-seconds");
  expect(latest).toBeTruthy();
  expect(latest).toBe(newest);
  await expect(page.getByTestId("parallelism-note")).toHaveText("Agent count isn't available from the ACCELQ API yet");
  await page.screenshot({ path: `${OUT}/regression-default.png`, fullPage: true });

  await page.getByRole("switch", { name: "Passed runs only" }).click();
  await expect(page).toHaveURL(/passed_only=true/);
  await regressionSettled(page);
  expect(await page.locator("[data-kpi=latest]").getAttribute("data-seconds")).toBe(
    await page.getByTestId("trend-newest").getAttribute("data-seconds"),
  );

  await page.getByRole("switch", { name: "Compare to previous period" }).click();
  await regressionSettled(page);
  await expect(page.locator("[data-delta]").first()).toContainText("vs previous 30d");
});

type Job = { id: number; is_regression: boolean };

test("regression: un-nominating every job shows the empty state; nominating brings it back", async ({ page }) => {
  await login(page, "/settings");
  const options = await page.request.get("/api/meta/filters");
  const jobs = ((await options.json()) as { data: { jobs: Job[] } }).data.jobs;
  const nominated = jobs.filter((j) => j.is_regression).map((j) => j.id);
  expect(nominated.length).toBeGreaterThan(0);

  try {
    await expect(page.getByTestId("regression-jobs")).toBeVisible();
    for (const id of nominated) {
      const box = page.locator(`input[data-job-id="${id}"]`);
      await box.uncheck();
      await expect(box).not.toBeChecked();
      await expect(box).toBeEnabled();
    }
    await page.goto("/regression");
    await expect(page.getByRole("heading", { name: "No regression job nominated" })).toBeVisible();
    await page.mouse.move(0, 0);
    await page.screenshot({ path: `${OUT}/regression-not-configured.png`, fullPage: true });

    await page.getByRole("link", { name: "Go to Settings" }).click();
    await expect(page).toHaveURL(/\/settings.*#regression$/);
    await page.getByPlaceholder("Search jobs or projects").fill("regression");
    const first = page.locator(`input[data-job-id="${nominated[0]}"]`);
    await first.check();
    await expect(first).toBeEnabled();
    await expect(first).toBeChecked();
    await page.goto("/regression");
    await regressionSettled(page);
  } finally {
    for (const id of nominated) await page.request.put(`/api/jobs/${id}/regression`, { data: { is_regression: true } });
  }
});

test("settings: a save persists after reload", async ({ page }) => {
  await login(page, "/settings");
  const form = page.getByTestId("settings-assets");
  const field = form.getByLabel("Stale after");
  await expect(field).toBeVisible();
  const original = Number(await field.inputValue());
  const changed = original + 7;
  try {
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await field.fill("0");
    await expect(form.getByRole("alert")).toBeVisible();
    await expect(form.getByRole("button", { name: "Save" })).toBeDisabled();
    await field.fill(String(changed));
    await form.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Assets settings saved")).toBeVisible();
    await page.reload();
    await expect(page.getByTestId("settings-assets").getByLabel("Stale after")).toHaveValue(String(changed));
  } finally {
    await page.request.put("/api/settings", { data: { stale_asset_days: original } });
  }
  await page.reload();
  await expect(page.getByTestId("settings-assets").getByLabel("Stale after")).toHaveValue(String(original));
  await expect(page.getByTestId("sync-status")).not.toHaveText("Checking…");
  await noLoading(page);
  await page.mouse.move(0, 0);
  await page.screenshot({ path: `${OUT}/settings.png`, fullPage: true });
});
