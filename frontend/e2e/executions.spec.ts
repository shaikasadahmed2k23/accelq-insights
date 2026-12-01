import { expect, test, type Page } from "@playwright/test";

import { login, noLoading, OUT, requirePassword, toNumber } from "./helpers";

test.beforeAll(requirePassword);

/** Wait until KPIs, both charts, breakdown and the runs table have real content. */
async function settled(page: Page) {
  await expect(page.locator("[data-kpi=runs]")).toBeVisible();
  await expect(page.locator(".recharts-surface")).toHaveCount(2);
  await expect(page.getByTestId("runs-total")).toBeVisible();
  await noLoading(page);
  await page.mouse.move(0, 0);
}

/** KPI "Runs" == sum of timeseries runs == Runs table total, as shown on screen. */
async function expectRunsReconcile(page: Page) {
  const kpi = toNumber(await page.locator("[data-kpi=runs]").innerText());
  const series = Number(await page.getByTestId("series-runs").first().getAttribute("data-total"));
  const table = Number(await page.getByTestId("runs-total").getAttribute("data-total"));
  const tableText = toNumber(await page.getByTestId("runs-total").innerText());
  expect(kpi).toBeGreaterThan(0);
  expect([series, table, tableText]).toEqual([kpi, kpi, kpi]);
  return kpi;
}

async function reloadKeepsUrl(page: Page) {
  const before = page.url();
  await page.reload();
  await settled(page);
  expect(page.url()).toBe(before);
}

test("default and compare screenshots; KPI runs reconcile with the chart and the table", async ({ page }) => {
  await login(page, "/executions");
  const errors: string[] = [];
  page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
  await settled(page);
  await expectRunsReconcile(page);
  await expect(page.locator("[data-delta]")).toHaveCount(0);
  await expect(page.locator("tbody [data-status]").first()).toBeVisible();
  await page.screenshot({ path: `${OUT}/executions-default.png`, fullPage: true });

  await page.getByRole("switch", { name: "Compare to previous period" }).click();
  await expect(page).toHaveURL(/compare=true/);
  await settled(page);
  await expect(page.locator("[data-delta]")).toHaveCount(4);
  await expect(page.locator("[data-delta]").first()).toContainText("vs previous 30d");
  // Current and previous period (the faded "in progress" segment is a separate series).
  await expect(page.locator(".series-current .recharts-line-curve")).toHaveCount(1);
  await expect(page.locator(".series-previous .recharts-line-curve")).toHaveCount(1);
  await page.screenshot({ path: `${OUT}/executions-compare.png`, fullPage: true });
  expect(errors).toEqual([]);
});

test("reconciliation holds for a filtered view", async ({ page }) => {
  await login(page, "/executions?range=7d&environments=staging&browsers=Chrome");
  await settled(page);
  await expectRunsReconcile(page);
});

test("breakdown row adds a global filter and reloads to the same state", async ({ page }) => {
  await login(page, "/executions");
  await settled(page);
  await page.getByRole("radio", { name: "Environment" }).click();
  await expect(page).toHaveURL(/breakdown=environment/);
  await expect(page.getByRole("button", { name: "Add Staging to the filters" })).toBeVisible();
  await noLoading(page);
  await page.getByText("Breakdown", { exact: true }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: `${OUT}/executions-breakdown-env.png`, fullPage: true });

  await page.getByRole("button", { name: "Add Staging to the filters" }).click();
  await expect(page).toHaveURL(/environments=staging/);
  await settled(page);
  await expect(page.getByRole("list", { name: "Active filters" })).toContainText("Staging");
  await reloadKeepsUrl(page);
  await expect(page.getByRole("radio", { name: "Environment" })).toHaveAttribute("aria-checked", "true");
  // The selected value is shown highlighted and is no longer offered as a drill-down.
  await expect(page.getByRole("button", { name: "Add Staging to the filters" })).toHaveCount(0);
  await expect(page.locator("[data-selected]")).toContainText("Staging");
  await expectRunsReconcile(page);
});

test("trigger segment is enabled when ACCELQ gave trigger data", async ({ page }) => {
  await login(page, "/executions?breakdown=trigger");
  await settled(page);
  await expect(page.getByRole("radio", { name: "Trigger" })).toHaveAttribute("aria-checked", "true");
  await expect(page.getByText("Trigger is not a dashboard filter")).toBeVisible();
});

test("clicking a timeseries bucket filters the runs to that bucket", async ({ page }) => {
  await login(page, "/executions?range=7d");
  await settled(page);
  // A drawn bar segment of the last day with runs (zero-height segments have no path).
  await page.locator(".recharts-bar-rectangle path").last().click();
  await expect(page).toHaveURL(/range=custom&from=\d{4}-\d{2}-\d{2}&to=\d{4}-\d{2}-\d{2}/);
  const url = new URL(page.url());
  expect(url.searchParams.get("from")).toBe(url.searchParams.get("to")); // a day bucket
  await settled(page);
  await expect(page.locator("#runs")).toBeInViewport();
  await expectRunsReconcile(page);
  await reloadKeepsUrl(page);
  // The custom segment shows the drilled day and is the selected range.
  const day = new Date(`${String(url.searchParams.get("from"))}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
  await expect(page.getByRole("radio", { name: day })).toHaveAttribute("aria-checked", "true");
});

test("clicking a top failing test lists the runs where it failed", async ({ page }) => {
  await login(page, "/executions");
  await settled(page);
  const first = page.getByRole("row", { name: /: show runs where it failed$/ }).first();
  const name = (await first.locator("td").first().innerText()).trim();
  const failures = toNumber(await first.locator("td").nth(2).innerText());
  await first.click();
  await expect(page).toHaveURL(/test_case_id=\d+&test_status=fail/);
  await settled(page);
  await expect(page.getByTestId("runs-total")).toHaveAttribute("data-total", String(failures));
  await expect(page.getByText(`Failed test: ${name}`)).toBeVisible();
  await reloadKeepsUrl(page);
  await expect(page.getByTestId("runs-total")).toHaveAttribute("data-total", String(failures));

  await page.getByRole("button", { name: "Remove test filter" }).click();
  await expect(page).not.toHaveURL(/test_case_id/);
});

test("run detail has its own URL, groups retries, and goes back with the filters", async ({ page }) => {
  const list = "/executions?range=7d&environments=staging&runs_sort=-fail_count";
  await login(page, list);
  await settled(page);
  await page.getByRole("row", { name: /^Run \d+, .*: open details$/ }).first().click();
  await expect(page).toHaveURL(/\/executions\/runs\/\d+\?range=7d&environments=staging&runs_sort=-fail_count$/);
  await expect(page.getByRole("link", { name: "Back to Executions" })).toBeVisible();
  await expect(page.getByText("Queue time")).toBeVisible();
  await expect(page.locator("table tbody tr").first()).toBeVisible();
  await noLoading(page);

  // Expand the first failure message for the screenshot.
  const message = page.locator("details summary").first();
  await message.click();
  await expect(page.locator("details[open] pre")).toBeVisible();
  await page.mouse.move(0, 0);
  await page.screenshot({ path: `${OUT}/run-detail.png`, fullPage: true });

  const detailUrl = page.url();
  await page.reload();
  await expect(page.getByText("Queue time")).toBeVisible();
  expect(page.url()).toBe(detailUrl);

  await page.getByRole("link", { name: "Back to Executions" }).click();
  await expect(page).toHaveURL(new RegExp(`${list.replace(/[?]/g, "\\?")}$`));
  await settled(page);
});

test("retries are grouped under their test with a 'Passed on retry' tag", async ({ page, request }) => {
  await login(page, "/executions");
  // Find a run with a test that passed on retry through the API (same session cookie).
  const cookies = await page.context().cookies();
  const headers = { cookie: cookies.map((c) => `${c.name}=${c.value}`).join("; ") };
  const runs = (await (await request.get("/api/runs?range=30d&page_size=60", { headers })).json()) as {
    data: { items: { id: number }[] };
  };
  let runId: number | null = null;
  for (const run of runs.data.items) {
    const detail = (await (await request.get(`/api/runs/${run.id}`, { headers })).json()) as {
      data: { test_results: { test_case_id: number; status: string; is_final_attempt: boolean }[] };
    };
    const retried = detail.data.test_results.find(
      (r) => r.is_final_attempt && r.status === "pass" && detail.data.test_results.some((o) => o.test_case_id === r.test_case_id && !o.is_final_attempt),
    );
    if (retried) {
      runId = run.id;
      break;
    }
  }
  expect(runId).not.toBeNull();
  await page.goto(`/executions/runs/${String(runId)}`);
  await expect(page.getByText("Passed on retry").first()).toBeVisible();
  await expect(page.locator("tr[data-nested]").first()).toContainText("Attempt 1");
});

test("empty runs table offers to clear the filters", async ({ page }) => {
  await login(page, "/executions?environments=no-such-env");
  await expect(page.getByText("No runs match these filters")).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page).toHaveURL(/\/executions$/);
  await settled(page);
});
