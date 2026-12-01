import { Clock } from "lucide-react";
import { useMemo } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { useRegressionParallelism, useRegressionSummary, useRegressionTrend, useSlowestTests } from "../../api/queries";
import type { RegressionSummary, SlowTest, TrendPoint } from "../../api/types";
import { Card } from "../../components/Card";
import { ChartCard } from "../../components/ChartCard";
import { DurationTrendChart } from "../../components/charts/DurationTrendChart";
import { DataTable, type Column } from "../../components/DataTable";
import { KpiDelta, KpiNote, KpiValue } from "../../components/Kpi";
import { Legend } from "../../components/Legend";
import { MetricCard } from "../../components/MetricCard";
import { RateBar } from "../../components/RateBar";
import { Toggle } from "../../components/Toggle";
import type { Filters } from "../../filters/filters";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { cardState, type CardState } from "../../lib/cardState";
import { formatCount, formatDateTime, formatDuration, formatExact, formatPct, humanize, previousLabel } from "../../lib/format";
import { useRegressionParams } from "./params";

/** "+3m 10s" / "−45s": signed duration difference. */
function signedDuration(seconds: number): string {
  if (Math.round(seconds) === 0) return "No change";
  return `${seconds > 0 ? "+" : "−"}${formatDuration(Math.abs(seconds))}`;
}

function NotConfigured() {
  const { search } = useLocation();
  return (
    <Card className="flex flex-col items-center px-6 py-16 text-center">
      <span className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-subtle">
        <Clock className="h-5 w-5 text-muted" aria-hidden />
      </span>
      <h2 className="text-[18px] font-semibold leading-7 text-text">No regression job nominated</h2>
      <p className="mt-1 max-w-[520px] text-[14px] text-muted">
        Regression time only uses the jobs the client nominates as full regression. The dashboard never guesses one from job
        names, so a job has to be nominated in Settings first.
      </p>
      <Link
        to={{ pathname: "/settings", search, hash: "#regression" }}
        className="mt-5 inline-flex h-9 items-center rounded bg-accent px-4 text-[14px] font-medium text-white hover:bg-accent-hover"
      >
        Go to Settings
      </Link>
    </Card>
  );
}

type KpiProps = { summary: RegressionSummary | undefined; state: CardState };

function RegressionKpis({ summary: s, state }: KpiProps) {
  const prev = s?.previous ?? null;
  const against = s?.previous_period ? previousLabel(s.previous_period) : "";
  const delta = (cur: number | null | undefined, before: number | null | undefined) =>
    prev && cur !== null && cur !== undefined && before !== null && before !== undefined ? (
      <KpiDelta
        text={signedDuration(cur - before)}
        change={Math.round(cur - before)}
        direction="lower-is-better"
        against={against}
      />
    ) : null;
  const latest = s?.latest ?? null;

  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="kpis">
      <MetricCard title="Latest duration" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="latest" data-seconds={latest?.duration_seconds ?? ""}>
                  {formatDuration(latest?.duration_seconds)}
                </span>
              </KpiValue>
              {delta(latest?.duration_seconds, prev?.latest_duration_seconds) ?? (
                <KpiNote>
                  {latest ? `${formatDateTime(latest.started_at)} · ${humanize(latest.status)}` : "No runs in this period"}
                </KpiNote>
              )}
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Average" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatDuration(s.avg_duration_seconds)}</KpiValue>
              {delta(s.avg_duration_seconds, prev?.avg_duration_seconds) ?? (
                <KpiNote>Over {formatCount(s.run_count)} runs</KpiNote>
              )}
            </>
          )
        }
      </MetricCard>
      <MetricCard title="p90" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatDuration(s.p90_duration_seconds)}</KpiValue>
              {delta(s.p90_duration_seconds, prev?.p90_duration_seconds) ?? <KpiNote>9 in 10 runs finish within this</KpiNote>}
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Avg queue time" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatDuration(s.queue?.avg_queue_seconds)}</KpiValue>
              {delta(s.queue?.avg_queue_seconds, prev?.avg_queue_seconds) ?? (
                <KpiNote>p90 {formatDuration(s.queue?.p90_queue_seconds)} · not part of the durations</KpiNote>
              )}
            </>
          )
        }
      </MetricCard>
    </div>
  );
}

/** Share bars are scaled to the largest share so the critical path stands out. */
function slowColumns(maxShare: number): Column<SlowTest>[] {
  return [
    {
      key: "test",
      header: "Test",
      render: (t) => (
        <span className="block min-w-0">
          <span className="block max-w-[420px] truncate font-medium" title={t.name}>
            {t.name}
          </span>
          <span className="text-[12px] text-muted">{t.accelq_test_id}</span>
        </span>
      ),
      sortValue: (t) => t.name,
    },
    {
      key: "avg",
      header: "Avg duration",
      align: "right",
      render: (t) => formatDuration(t.avg_duration_seconds),
      sortValue: (t) => t.avg_duration_seconds,
    },
    {
      key: "max",
      header: "Max duration",
      align: "right",
      render: (t) => formatDuration(t.max_duration_seconds),
      sortValue: (t) => t.max_duration_seconds,
    },
    {
      key: "runs",
      header: "Runs",
      align: "right",
      render: (t) => formatExact(t.executions),
      sortValue: (t) => t.executions,
    },
    {
      key: "share",
      header: "Share of run time",
      align: "right",
      width: "240px",
      render: (t) => (
        <RateBar value={t.share_of_avg_run_pct} max={maxShare} width={120} label={formatPct(t.share_of_avg_run_pct)} />
      ),
      sortValue: (t) => t.share_of_avg_run_pct,
    },
  ];
}

function JobPicker({
  summary,
  value,
  onChange,
}: {
  summary: RegressionSummary;
  value: number | null;
  onChange: (id: number | null) => void;
}) {
  if (summary.nominated_jobs.length < 2) return null;
  return (
    <label className="flex items-center gap-2 text-[13px] text-muted">
      Regression job
      <select
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        className="h-9 rounded border border-border bg-surface px-2.5 text-[14px] text-text"
      >
        <option value="">All nominated jobs ({summary.nominated_jobs.length})</option>
        {summary.nominated_jobs.map((j) => (
          <option key={j.id} value={j.id}>
            {j.project_name} · {j.name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function RegressionPage() {
  const { filters } = useFilters();
  const [params, setParams] = useRegressionParams();
  const navigate = useNavigate();
  const { search } = useLocation();

  // The picked job narrows the global job filter for this page only.
  const scoped: Filters = useMemo(
    () => (params.jobId === null ? filters : { ...filters, job_ids: [params.jobId] }),
    [filters, params.jobId],
  );
  const q = { pass_only: params.passedOnly };
  const summary = useRegressionSummary(scoped, q);
  const trend = useRegressionTrend(scoped, q);
  const slowest = useSlowestTests(scoped, q, 20);
  const parallelism = useRegressionParallelism(scoped);
  useReportPageMeta([summary.data?.meta, trend.data?.meta, slowest.data?.meta]);

  const s = summary.data?.data;
  if (s && !s.configured) return <NotConfigured />;

  const noMatch = s?.message ?? false;
  const kpiState = cardState(summary, noMatch);
  const points = trend.data?.data.points ?? [];
  const timed = points.filter((p) => p.duration_seconds !== null);
  const newest = timed.at(-1);
  const trendState = cardState(trend, noMatch || (timed.length === 0 && "No regression runs in this period."));
  const slowTests = slowest.data?.data.tests ?? [];
  const maxShare = Math.max(0, ...slowTests.map((t) => t.share_of_avg_run_pct ?? 0));
  const slowState = cardState(slowest, noMatch || (slowTests.length === 0 && "No timed test results in these runs."));

  const openRun = (point: TrendPoint) => navigate({ pathname: `/executions/runs/${point.run_id}`, search });

  return (
    <div className="space-y-3">
      <Card className="flex flex-wrap items-center gap-x-5 gap-y-2 py-2.5">
        <span className="text-[13px] text-muted">
          {s ? (
            <>
              Using <span className="font-medium text-text">{s.jobs.map((j) => j.name).join(", ") || "no job"}</span>
              {" · nominated in Settings"}
            </>
          ) : (
            "Loading nominated jobs…"
          )}
        </span>
        <div className="ml-auto flex items-center gap-4">
          {s && <JobPicker summary={s} value={params.jobId} onChange={(jobId) => setParams({ jobId })} />}
          <Toggle label="Passed runs only" checked={params.passedOnly} onChange={(passedOnly) => setParams({ passedOnly })} />
        </div>
      </Card>

      <RegressionKpis summary={s} state={kpiState} />

      <ChartCard
        title="Duration trend"
        aside={
          newest && (
            <span className="text-[13px] text-muted" data-testid="trend-newest" data-seconds={newest.duration_seconds ?? ""}>
              {formatCount(timed.length)} runs · newest {formatDuration(newest.duration_seconds)}
            </span>
          )
        }
        state={trendState}
        height={240}
        legend={
          <Legend
            items={[
              { label: "Duration", color: "var(--text)" },
              { label: "Queue time", color: "var(--neutral)" },
              {
                label: "p90 duration",
                color: "var(--text-muted)",
                dashed: true,
              },
            ]}
          />
        }
      >
        {() => <DurationTrendChart points={timed} p90={s?.p90_duration_seconds ?? null} onPointClick={openRun} />}
      </ChartCard>

      <Card className="flex flex-wrap items-baseline gap-x-3 py-3">
        <h2 className="text-[15px] font-semibold leading-6 text-text">Parallelisation impact</h2>
        <p className="text-[13px] text-muted" data-testid="parallelism-note">
          {/* The API has no agent count yet (available is always false), so there is no chart to draw. */}
          {parallelism.isPending ? "Loading…" : "Agent count isn't available from the ACCELQ API yet"}
        </p>
      </Card>

      <DataTable
        title="Slowest tests (critical path)"
        actions={
          slowest.data?.data.avg_run_duration_seconds ? (
            <span className="text-[12px] text-muted">
              Share of an average {formatDuration(slowest.data.data.avg_run_duration_seconds)} run
            </span>
          ) : null
        }
        caption="Tests with the longest average duration in regression runs"
        columns={slowColumns(maxShare)}
        rows={slowTests}
        rowKey={(t) => t.test_case_id}
        state={slowState}
        defaultSort={{ key: "avg", dir: "desc" }}
        skeletonRows={8}
        dense
      />
    </div>
  );
}
