import type { useFlakinessByDimension, useFlakinessSummary, useFlakyTests, FlakinessDimension } from "../../api/queries";
import type { FlakinessSummary, FlakyTest, ProjectFlakiness } from "../../api/types";
import { Badge } from "../../components/Badge";
import { BarList } from "../../components/BarList";
import { Card, StateBody } from "../../components/Card";
import { HourBarChart } from "../../components/charts/HourBarChart";
import { DataTable, type Column } from "../../components/DataTable";
import { KpiNote, KpiValue } from "../../components/Kpi";
import { Legend } from "../../components/Legend";
import { MetricCard } from "../../components/MetricCard";
import { RateBar } from "../../components/RateBar";
import { SegmentedControl } from "../../components/SegmentedControl";
import { ChartSkeleton, Skeleton } from "../../components/Skeleton";
import { TimelineStrip } from "../../components/TimelineStrip";
import { cardState } from "../../lib/cardState";
import { formatCount, formatPct, humanize } from "../../lib/format";
import { DIMENSIONS } from "./params";

/** Flaky rates in fail red; anything under the threshold in neutral grey. */
const rateColor = (rate: number | null, threshold: number) => (rate !== null && rate >= threshold ? "var(--fail)" : "var(--neutral)");

export function FlakinessKpis({ query }: { query: ReturnType<typeof useFlakinessSummary> }) {
  const s = query.data?.data;
  const state = cardState(query, false);
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="kpis">
      <MetricCard title="Overall flakiness rate" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatPct(s.flakiness_rate)}</KpiValue>
              <KpiNote>Result flips over each test&apos;s last {s.params.last_n} runs</KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Flaky tests" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="flaky">{formatCount(s.flaky_test_count)}</span>
              </KpiValue>
              <KpiNote>
                At or above {formatPct(s.params.threshold_pct)}, or flaky on the same build
              </KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Rerun-to-pass rate" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatPct(s.rerun_to_pass_rate)}</KpiValue>
              <KpiNote>
                <span className="block">
                  {s.retried_failures > 0
                    ? `${formatCount(s.retries_passed)} of ${formatCount(s.retried_failures)} retried failures passed`
                    : "No failures were retried"}
                </span>
                <span className="block" data-testid="outage-retries-excluded">
                  {formatCount(s.outage_retries_excluded)} retries in outage runs excluded
                </span>
              </KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Tests evaluated" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="evaluated">{formatCount(s.tests_evaluated)}</span>
              </KpiValue>
              <KpiNote>
                <span className="block" data-testid="low-confidence-excluded">
                  {formatCount(s.low_confidence_tests)} low-confidence excluded
                </span>
                <span className="block" data-testid="outage-excluded">
                  {formatCount(s.params.outage_runs_excluded)} outage runs excluded
                </span>
              </KpiNote>
            </>
          )
        }
      </MetricCard>
    </div>
  );
}

type ProjectTableProps = {
  query: ReturnType<typeof useFlakinessSummary>;
  selected: readonly number[];
  onAddProject: (projectId: number) => void;
};

export function ProjectFlakinessTable({ query, selected, onAddProject }: ProjectTableProps) {
  const s: FlakinessSummary | undefined = query.data?.data;
  const rows = s?.per_project ?? [];
  const threshold = s?.params.threshold_pct ?? 0;
  // Bars share one scale (the largest project rate) so projects compare at a glance.
  const maxRate = Math.max(0, ...rows.map((r) => r.flakiness_rate ?? 0));
  const state = cardState(query, rows.length === 0 && "No test results for these filters.");
  const columns: Column<ProjectFlakiness>[] = [
    {
      key: "project",
      header: "Project",
      render: (r) => <span className="whitespace-nowrap font-medium">{r.project_name}</span>,
      sortValue: (r) => r.project_name,
    },
    {
      key: "evaluated",
      header: "Tests evaluated",
      align: "right",
      render: (r) => formatCount(r.tests_evaluated),
      sortValue: (r) => r.tests_evaluated,
      total: s && formatCount(s.tests_evaluated),
    },
    {
      key: "flaky",
      header: "Flaky tests",
      align: "right",
      render: (r) => <span data-project-flaky={r.flaky_test_count}>{formatCount(r.flaky_test_count)}</span>,
      sortValue: (r) => r.flaky_test_count,
      total: s && <span data-total-flaky={s.flaky_test_count}>{formatCount(s.flaky_test_count)}</span>,
    },
    {
      key: "rate",
      header: "Rate",
      align: "right",
      render: (r) => <RateBar value={r.flakiness_rate} max={maxRate} width={56} color={rateColor(r.flakiness_rate, threshold)} />,
      sortValue: (r) => r.flakiness_rate,
      total: s && <RateBar value={s.flakiness_rate} max={maxRate} width={56} color={rateColor(s.flakiness_rate, threshold)} />,
    },
  ];
  return (
    <DataTable
      title="Flakiness by project"
      actions={<span className="text-[12px] text-muted">Click a project to filter by it</span>}
      caption="Flakiness per project; the total row is the whole selection"
      columns={columns}
      rows={rows}
      rowKey={(r) => r.project_id}
      state={state}
      defaultSort={{ key: "rate", dir: "desc" }}
      onRowClick={(r) => (selected.includes(r.project_id) ? undefined : onAddProject(r.project_id))}
      rowLabel={(r) => `${r.project_name}: filter by this project`}
      totalLabel="All"
      skeletonRows={4}
    />
  );
}

function testColumns(threshold: number): Column<FlakyTest>[] {
  return [
    {
      key: "test",
      header: "Test",
      render: (t) => (
        <span className="block min-w-0" data-flaky-row data-low-confidence={t.low_confidence || undefined}>
          <span className={`block max-w-[300px] truncate font-medium ${t.low_confidence ? "text-muted" : ""}`} title={t.name}>
            {t.name}
          </span>
          <span className="flex items-center gap-1.5 text-[12px] text-muted">
            {t.accelq_test_id}
            {t.low_confidence && (
              <Badge tone="outline" title="Fewer results than Min runs: listed, but not counted">
                Low confidence
              </Badge>
            )}
          </span>
        </span>
      ),
    },
    { key: "project", header: "Project", render: (t) => <span className="whitespace-nowrap">{t.project_name}</span> },
    {
      key: "rate",
      header: "Flakiness rate",
      align: "right",
      render: (t) => <RateBar value={t.flakiness_rate} width={56} color={t.low_confidence ? "var(--neutral)" : rateColor(t.flakiness_rate, threshold)} />,
    },
    { key: "flips", header: "Flips", align: "right", render: (t) => formatCount(t.flips) },
    { key: "runs", header: "Runs", align: "right", render: (t) => formatCount(t.runs) },
    {
      key: "same_build",
      header: "Same build",
      render: (t) =>
        t.same_build_flaky ? (
          <Badge tone="outline" title="Passed and failed on the same build version">
            Same build
          </Badge>
        ) : (
          <span className="text-muted">No</span>
        ),
    },
    {
      key: "timeline",
      header: "Timeline (oldest → newest)",
      width: "34%",
      render: (t) => <TimelineStrip entries={t.timeline} label={`${t.name}: results, oldest to newest`} />,
    },
  ];
}

export function FlakyTestsCard({ query, threshold }: { query: ReturnType<typeof useFlakyTests>; threshold: number }) {
  const tests = query.data?.data.tests ?? [];
  const state = cardState(query, tests.length === 0 && "No tests are above the flakiness threshold for these filters.");
  const lowConfidence = tests.filter((t) => t.low_confidence).length;
  return (
    <DataTable
      title="Top 20 flaky tests"
      actions={
        <>
          <Legend
            align="left"
            items={[
              { label: "Pass", color: "var(--pass)", square: true },
              { label: "Fail", color: "var(--fail)", square: true },
              { label: "Not run / skipped", color: "var(--neutral)", square: true },
              { label: "Outage run, excluded", color: "var(--neutral)", square: true, outline: "var(--fail)" },
            ]}
          />
          {lowConfidence > 0 && <span className="text-[12px] text-muted">· {lowConfidence} low confidence, listed last</span>}
        </>
      }
      caption="Most flaky tests, confident tests first, with their recent results"
      columns={testColumns(threshold)}
      rows={tests}
      rowKey={(t) => t.test_case_id}
      state={state}
      skeletonRows={8}
      dense
    />
  );
}

type DimensionCardProps = {
  query: ReturnType<typeof useFlakinessByDimension>;
  by: FlakinessDimension;
  onBy: (by: FlakinessDimension) => void;
  tz: string;
  threshold: number;
};

export function DimensionCard({ query, by, onBy, tz, threshold }: DimensionCardProps) {
  const data = query.data?.data;
  // keepPreviousData: while switching dimension, don't draw the old dimension's items in the new layout.
  const items = data?.by === by ? data.items : [];
  const stale = data !== undefined && data.by !== by;
  const evaluated = items.filter((i) => i.tests_evaluated > 0);
  const state = stale ? { status: "loading" as const } : cardState(query, evaluated.length === 0 && "No tests have enough results to rate by this dimension.");

  return (
    <Card>
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">Flakiness by dimension</h2>
        <div className="flex items-center gap-3">
          {by === "hour_of_day" && <span className="text-[13px] text-muted">Hours in your local time ({tz})</span>}
          <SegmentedControl label="Dimension" size="sm" segments={DIMENSIONS} value={by} onSelect={onBy} />
        </div>
      </header>
      {by === "hour_of_day" ? (
        <div style={{ height: 220 }} data-testid="hour-chart">
          <StateBody state={state} skeleton={<ChartSkeleton />}>
            {() => <HourBarChart items={items} tzLabel={tz} />}
          </StateBody>
        </div>
      ) : (
        <StateBody
          state={state}
          skeleton={
            <div className="space-y-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-5 w-full" />
              ))}
            </div>
          }
        >
          {() => (
            <BarList
              label={`Flakiness rate by ${by}`}
              valueHeaders={["Flakiness", "Tests evaluated", "Fail rate"]}
              rows={items.map((i) => {
                const label = i.value === null ? "Unknown" : by === "environment" ? humanize(i.value) : i.value;
                return {
                  key: i.value ?? "unknown",
                  label,
                  segments: [{ label: "Flakiness rate", value: i.flakiness_rate ?? 0, color: rateColor(i.flakiness_rate, threshold) }],
                  values: [formatPct(i.flakiness_rate), formatCount(i.tests_evaluated), formatPct(i.fail_rate)],
                };
              })}
            />
          )}
        </StateBody>
      )}
    </Card>
  );
}
