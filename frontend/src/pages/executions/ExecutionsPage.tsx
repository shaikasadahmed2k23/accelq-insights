import { useCallback } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";

import {
  useExecutionsSummary,
  useExecutionsTimeseries,
  useFilterOptions,
  useTopFailingTests,
  type Granularity,
} from "../../api/queries";
import type { FailingTest, RunListItem, TimeseriesPoint } from "../../api/types";
import { ChartCard } from "../../components/ChartCard";
import { ExecutionsBarChart } from "../../components/charts/ExecutionsBarChart";
import { PassRateLineChart } from "../../components/charts/PassRateLineChart";
import { Legend } from "../../components/Legend";
import { SegmentedControl } from "../../components/SegmentedControl";
import { rangeDays, type Filters } from "../../filters/filters";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { cardState } from "../../lib/cardState";
import { formatDateSpan, formatExact } from "../../lib/format";
import { BreakdownCard } from "./BreakdownCard";
import { FailureCategoriesCard, QueueCard, TopFailingTestsCard } from "./FailureCards";
import { KpiRow } from "./KpiRow";
import { availableBreakdowns, useExecutionsParams } from "./params";
import { RUNS_ANCHOR, RunsCard } from "./RunsCard";

const PASS = "var(--pass)";
const FAIL = "var(--fail)";
const NEUTRAL = "var(--neutral)";
const NEUTRAL_SOFT = "var(--neutral-soft)";

const GRANULARITIES: readonly { key: Granularity; label: string }[] = [
  { key: "day", label: "Day" },
  { key: "week", label: "Week" },
];

/** The UTC day a bucket ends on (bucket_end is exclusive). */
function lastDayOf(point: TimeseriesPoint): string {
  return new Date(Date.parse(point.bucket_end) - 86_400_000).toISOString().slice(0, 10);
}

function scrollToRuns() {
  // After the URL update has rendered.
  requestAnimationFrame(() => document.getElementById(RUNS_ANCHOR)?.scrollIntoView({ behavior: "smooth", block: "start" }));
}

export function ExecutionsPage() {
  const { filters, update } = useFilters();
  const [params, setParams] = useExecutionsParams();
  const [, setSearch] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();

  const granularity: Granularity = params.granularity ?? (rangeDays(filters) <= 31 ? "day" : "week");
  const summary = useExecutionsSummary(filters);
  const series = useExecutionsTimeseries(filters, granularity);
  const options = useFilterOptions(filters.tenant_id);
  const topTests = useTopFailingTests(filters, 20);
  useReportPageMeta([summary.data?.meta, series.data?.meta]);

  const available = availableBreakdowns(options.data?.data);
  const breakdown = options.data && !available[params.breakdown] ? "project" : params.breakdown;

  const ts = series.data?.data;
  const period = series.data?.meta.filters_applied.period;
  const previous = filters.compare ? ts?.previous_points : null;
  const noTests = ts?.points.every((p) => p.runs === 0) && "No runs in this period for the selected filters.";
  const chartState = cardState(series, noTests ?? false);
  const seriesRuns = ts?.points.reduce((sum, p) => sum + p.runs, 0);
  const periodLabel = period ? (
    <span className="text-[13px] text-muted">
      {seriesRuns !== undefined && (
        <span data-testid="series-runs" data-total={seriesRuns}>
          {formatExact(seriesRuns)} runs ·{" "}
        </span>
      )}
      {formatDateSpan(period.from, period.to)}
    </span>
  ) : null;

  const drillToBucket = (point: TimeseriesPoint) => {
    update({ range: "custom", from: point.bucket_start.slice(0, 10), to: lastDayOf(point) });
    scrollToRuns();
  };

  const addFilter = (patch: Partial<Filters>) => update(patch);

  const openTest = (test: FailingTest) => {
    setParams({ testCaseId: test.test_case_id, testStatus: "fail", page: 1 });
    scrollToRuns();
  };

  const openRun = (run: RunListItem) => navigate({ pathname: `/executions/runs/${run.id}`, search: location.search });

  const clearFilters = useCallback(() => {
    setSearch((current) => {
      const next = new URLSearchParams();
      const tenant = current.get("tenant_id");
      if (tenant) next.set("tenant_id", tenant);
      return next;
    });
  }, [setSearch]);

  const testName = topTests.data?.data.find((t) => t.test_case_id === params.testCaseId)?.name ?? null;

  const granularityControl = (
    <SegmentedControl label="Granularity" size="sm" segments={GRANULARITIES} value={granularity} onSelect={(g) => setParams({ granularity: g })} />
  );

  return (
    <div className="space-y-3">
      <KpiRow query={summary} />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
        <ChartCard
          title="Executions over time"
          aside={
            <>
              {periodLabel}
              {granularityControl}
            </>
          }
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
          {() => ts && <ExecutionsBarChart points={ts.points} onBucketClick={drillToBucket} />}
        </ChartCard>
        <ChartCard
          title="Pass rate"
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
          {() => ts && <PassRateLineChart points={ts.points} previous={previous} onBucketClick={drillToBucket} />}
        </ChartCard>
      </div>

      <BreakdownCard
        filters={filters}
        by={breakdown}
        options={options.data?.data}
        onBy={(by) => setParams({ breakdown: by })}
        onAddFilter={addFilter}
      />

      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-[1.45fr_1fr]">
        <TopFailingTestsCard filters={filters} onOpen={openTest} />
        <div className="space-y-3">
          <FailureCategoriesCard filters={filters} />
          <QueueCard filters={filters} />
        </div>
      </div>

      <RunsCard
        filters={filters}
        params={params}
        testName={testName}
        onParams={setParams}
        onOpenRun={openRun}
        onClearFilters={clearFilters}
      />
    </div>
  );
}
