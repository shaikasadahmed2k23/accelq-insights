import { useMemo } from "react";
import { useNavigate } from "react-router-dom";

import { useExecutionsTimeseries, useSnapshot, type Granularity } from "../api/queries";
import type { AssetType, Meta, ProjectSnapshot, Snapshot } from "../api/types";
import { Badge } from "../components/Badge";
import { ChartCard } from "../components/ChartCard";
import { ExecutionsBarChart } from "../components/charts/ExecutionsBarChart";
import { PassRateLineChart } from "../components/charts/PassRateLineChart";
import { DataTable, type Column } from "../components/DataTable";
import { Legend } from "../components/Legend";
import { MetricCard } from "../components/MetricCard";
import { StackedBar } from "../components/StackedBar";
import { rangeDays, writeFilters, type Filters } from "../filters/filters";
import { useReportPageMeta } from "../filters/pageMeta";
import { useFilters } from "../filters/useFilters";
import { cardState } from "../lib/cardState";
import { formatCount, formatDateSpan, formatDateTime, formatPct, EMPTY } from "../lib/format";

const ASSET_LABELS: Record<AssetType, string> = {
  test: "Tests",
  reusable_action: "Reusable actions",
  scenario: "Scenarios",
  test_data: "Test data",
};
const ASSET_ORDER: readonly AssetType[] = ["test", "reusable_action", "scenario", "test_data"];

const FILTER_LABELS: Record<string, string> = {
  job_ids: "Job / Suite",
  environments: "Environment",
  browsers: "Browser",
  os: "OS",
};

const PASS = "var(--pass)";
const FAIL = "var(--fail)";
const NEUTRAL = "var(--neutral)";
const NEUTRAL_SOFT = "var(--neutral-soft)";

/** Scope note for blocks that ignore the date range; names other active filters they ignore too. */
function ScopeNote({ meta, filters, label }: { meta: Meta | undefined; filters: Filters; label: string }) {
  const ignoredActive = (meta?.filters_applied.ignored ?? []).filter((key) => {
    const value = filters[key as keyof Filters];
    return Array.isArray(value) && value.length > 0;
  });
  const extra = ignoredActive.map((key) => FILTER_LABELS[key] ?? key);
  const title = `Not affected by the date range${extra.length ? ` or the ${extra.join(", ")} filter${extra.length > 1 ? "s" : ""}` : ""}.`;
  return <Badge title={title}>{label}</Badge>;
}

function SourceBadge({ meta, section }: { meta: Meta | undefined; section?: string }) {
  if (!meta) return null;
  const source = (section ? meta.section_sources[section] : undefined) ?? meta.data_source;
  return source === "unconfirmed" ? (
    <Badge tone="outline" title="ACCELQ has not confirmed the endpoint this data comes from yet.">
      Source unconfirmed
    </Badge>
  ) : null;
}

function PassRateCell({ value }: { value: number | null }) {
  return (
    <span className="flex items-center gap-3">
      <span className="w-12 text-right">{formatPct(value)}</span>
      <span aria-hidden className="h-1.5 w-full max-w-[150px] overflow-hidden rounded-full bg-subtle">
        <span className="block h-full rounded-full bg-pass" style={{ width: `${value ?? 0}%` }} />
      </span>
    </span>
  );
}

function assetsTotal(snapshot: Snapshot): number {
  return Object.values(snapshot.assets_by_type).reduce((sum, n) => sum + n, 0);
}

/** Total row cells come from snapshot.totals (summed in SQL over the same rows). */
function projectColumns(snapshot: Snapshot | undefined, meta: Meta | undefined): Column<ProjectSnapshot>[] {
  const totals = snapshot?.totals;
  return [
    {
      key: "project",
      header: "Project",
      width: "19%",
      render: (p) => <span className="font-medium">{p.project_name}</span>,
      sortValue: (p) => p.project_name,
    },
    {
      key: "runs",
      header: "Total runs",
      group: "All-time",
      align: "right",
      width: "10%",
      render: (p) => formatCount(p.all_time_total_runs),
      sortValue: (p) => p.all_time_total_runs,
      total: formatCount(totals?.all_time_total_runs),
    },
    {
      key: "last_run_at",
      header: "Date",
      group: "Last run",
      width: "17%",
      render: (p) => formatDateTime(p.last_run_at),
      sortValue: (p) => p.last_run_at,
      total: EMPTY,
    },
    {
      key: "pass",
      header: "Pass",
      group: "Last run",
      align: "right",
      width: "8%",
      render: (p) => formatCount(p.last_run_pass_count),
      sortValue: (p) => p.last_run_pass_count,
      total: formatCount(totals?.last_run_pass_count),
    },
    {
      key: "fail",
      header: "Fail",
      group: "Last run",
      align: "right",
      width: "8%",
      render: (p) => formatCount(p.last_run_fail_count),
      sortValue: (p) => p.last_run_fail_count,
      total: formatCount(totals?.last_run_fail_count),
    },
    {
      key: "not_run",
      header: "Not run",
      group: "Last run",
      align: "right",
      width: "9%",
      render: (p) => formatCount(p.last_run_not_run_count),
      sortValue: (p) => p.last_run_not_run_count,
      total: formatCount(totals?.last_run_not_run_count),
    },
    {
      key: "pass_rate",
      header: "Pass rate",
      group: "All-time",
      width: "21%",
      render: (p) => <PassRateCell value={p.all_time_pass_rate} />,
      sortValue: (p) => p.all_time_pass_rate,
      total: totals ? <PassRateCell value={totals.all_time_pass_rate} /> : null,
    },
    {
      key: "assets",
      header: (
        <span className="inline-flex items-center gap-1.5">
          Assets
          <SourceBadge meta={meta} section="per_project.assets_total" />
        </span>
      ),
      group: "Today",
      align: "right",
      width: "8%",
      render: (p) => formatCount(p.assets_total),
      sortValue: (p) => p.assets_total,
      total: formatCount(totals?.assets_total),
    },
  ];
}

export function SnapshotPage() {
  const { filters } = useFilters();
  const navigate = useNavigate();
  const snapshot = useSnapshot(filters);
  const granularity: Granularity = rangeDays(filters) <= 31 ? "day" : "week";
  const series = useExecutionsTimeseries(filters, granularity);
  useReportPageMeta([snapshot.data?.meta, series.data?.meta]);

  const snap = snapshot.data?.data;
  const meta = snapshot.data?.meta;
  const columns = useMemo(() => projectColumns(snap, meta), [snap, meta]);

  const noProjects = snap?.per_project.length === 0 && "No projects match the selected filters.";
  const totalsState = cardState(snapshot, noProjects || (snap?.all_time_total_runs === 0 && "No runs collected yet."));
  const status = snap?.current_status;
  const statusState = cardState(snapshot, noProjects || (status?.last_run_total_count === 0 && "No completed runs with test results yet."));
  const assetsState = cardState(snapshot, noProjects || (!!snap && assetsTotal(snap) === 0 && "No assets found."));
  const tableState = cardState(snapshot, noProjects);

  const ts = series.data?.data;
  const period = series.data?.meta.filters_applied.period;
  const previous = filters.compare ? ts?.previous_points : null;
  const noTests = ts?.points.every((p) => p.tests_executed === 0) && "No test executions in this period for the selected filters.";
  const chartState = cardState(series, noTests ?? false);
  const periodLabel = period ? <span className="text-[13px] text-muted">{formatDateSpan(period.from, period.to)}</span> : null;

  const openProject = (p: ProjectSnapshot) =>
    navigate({ pathname: "/executions", search: writeFilters({ ...filters, project_ids: [p.project_id] }).toString() });

  const skippedPct = status && status.last_run_total_count > 0 ? (100 * status.last_run_skipped_count) / status.last_run_total_count : 0;

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-[1fr_1.55fr_1.3fr]">
        <MetricCard
          title="Total executions"
          state={totalsState}
          footer={<ScopeNote meta={meta} filters={filters} label="All-time · ignores date range" />}
        >
          {() => (
            <>
              <p className="text-[32px] font-bold leading-10 tracking-[-0.01em] text-text">
                {formatCount(snap?.all_time_total_runs)} runs
              </p>
              <p className="mt-0.5 text-[15px] text-muted">{formatCount(snap?.all_time_tests_executed)} test cases executed</p>
            </>
          )}
        </MetricCard>

        <MetricCard
          title="Current status (last execution per project)"
          state={statusState}
          footer={
            status && (
              <>
                <span className="text-[13px] text-muted">
                  {formatCount(status.last_run_total_count)} tests · {status.projects_included}{" "}
                  {status.projects_included === 1 ? "project" : "projects"}
                </span>
                <ScopeNote meta={meta} filters={filters} label="Latest run · ignores date range" />
              </>
            )
          }
        >
          {() =>
            status && (
              <div className="space-y-3">
                <StackedBar
                  label={`Last run per project: ${formatPct(status.last_run_pass_pct)} pass, ${formatPct(status.last_run_fail_pct)} fail, ${formatPct(status.last_run_not_run_pct)} not run`}
                  segments={[
                    { label: "Pass", value: status.last_run_pass_count, color: PASS },
                    { label: "Fail", value: status.last_run_fail_count, color: FAIL },
                    { label: "Not run", value: status.last_run_not_run_count, color: NEUTRAL },
                    { label: "Skipped", value: status.last_run_skipped_count, color: NEUTRAL_SOFT },
                  ]}
                />
                <Legend
                  align="left"
                  items={[
                    { label: "Pass", value: formatPct(status.last_run_pass_pct), color: PASS },
                    { label: "Fail", value: formatPct(status.last_run_fail_pct), color: FAIL },
                    { label: "Not run", value: formatPct(status.last_run_not_run_pct), color: NEUTRAL },
                    ...(status.last_run_skipped_count > 0 ? [{ label: "Skipped", value: formatPct(skippedPct), color: NEUTRAL_SOFT }] : []),
                  ]}
                />
              </div>
            )
          }
        </MetricCard>

        <MetricCard
          title="Total assets today"
          state={assetsState}
          aside={
            <>
              <SourceBadge meta={meta} section="assets_by_type" />
              <ScopeNote meta={meta} filters={filters} label="All-time · ignores date range" />
            </>
          }
        >
          {() =>
            snap && (
              <>
                <p className="text-[32px] font-bold leading-10 tracking-[-0.01em] text-text">{formatCount(assetsTotal(snap))}</p>
                <p className="mt-0.5 text-[13px] leading-5 text-muted">
                  {ASSET_ORDER.map((type, i) => (
                    <span key={type} className="whitespace-nowrap">
                      {i > 0 && " · "}
                      {ASSET_LABELS[type]} <span className="font-semibold text-text">{formatCount(snap.assets_by_type[type] ?? 0)}</span>
                    </span>
                  ))}
                </p>
              </>
            )
          }
        </MetricCard>
      </div>

      <DataTable
        caption="Projects: all-time totals, last run results and assets"
        columns={columns}
        rows={snap?.per_project ?? []}
        rowKey={(p) => p.project_id}
        state={tableState}
        defaultSort={{ key: "runs", dir: "desc" }}
        onRowClick={openProject}
        rowLabel={(p) => `${p.project_name}: open executions`}
        totalLabel="Total"
      />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        <ChartCard
          title="Executions over time"
          aside={periodLabel}
          state={chartState}
          height={188}
          legend={
            <Legend
              items={[
                { label: "Pass", color: PASS },
                { label: "Fail", color: FAIL },
                { label: "Skipped", color: NEUTRAL_SOFT },
              ]}
            />
          }
        >
          {() => ts && <ExecutionsBarChart points={ts.points} />}
        </ChartCard>
        <ChartCard
          title="Pass rate trend"
          aside={periodLabel}
          state={chartState}
          height={188}
          legend={
            <Legend
              items={[
                { label: "Current period", color: "var(--text)" },
                ...(previous ? [{ label: "Previous period", color: NEUTRAL, dashed: true }] : []),
              ]}
            />
          }
        >
          {() => ts && <PassRateLineChart points={ts.points} previous={previous} />}
        </ChartCard>
      </div>
    </div>
  );
}
