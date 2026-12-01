import { useMemo } from "react";

import type {
  AssetsMode,
  useAssetMaintenance,
  useAssetsByCreator,
  useAssetSummary,
  useAssetTimeseries,
  useAssetVelocity,
  useReuseRatio,
  useStaleAssets,
} from "../../api/queries";
import type { AssetType, CreatorCell, StaleAsset, TypedPoint } from "../../api/types";
import { Card, StateBody } from "../../components/Card";
import { ChartCard } from "../../components/ChartCard";
import { TypedAreaChart } from "../../components/charts/TypedAreaChart";
import { TypedBarChart, type TypedBar } from "../../components/charts/TypedBarChart";
import { DataTable, type Column } from "../../components/DataTable";
import { HoverTip } from "../../components/HoverTip";
import { KpiNote, KpiValue } from "../../components/Kpi";
import { Legend } from "../../components/Legend";
import { MetricCard } from "../../components/MetricCard";
import { NumberField } from "../../components/NumberField";
import { Pagination } from "../../components/Pagination";
import { RateBar } from "../../components/RateBar";
import { SegmentedControl } from "../../components/SegmentedControl";
import { Skeleton } from "../../components/Skeleton";
import { ASSET_TYPE_COLOR, ASSET_TYPE_LABEL, ASSET_TYPES } from "../../lib/assetTypes";
import { cardState } from "../../lib/cardState";
import { formatBucket, formatBucketRange, formatCount, partialReason, formatDateTime, formatExact, formatMonth, formatPct } from "../../lib/format";
import { MODES, STALE_PAGE_SIZE, staleSortFromTable, staleSortToTable, type AssetsParams } from "./params";

const TYPE_SERIES = ASSET_TYPES.map((t) => ({ key: t.key, label: t.label, color: t.color }));
const TYPE_LEGEND = <Legend items={ASSET_TYPES.map((t) => ({ label: t.label, color: t.color }))} />;
const sum = (byType: Record<string, number>) => Object.values(byType).reduce((a, b) => a + b, 0);

function TypeDot({ type }: { type: AssetType }) {
  return <span aria-hidden className="inline-block h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: ASSET_TYPE_COLOR[type] }} />;
}

/** "● 412 ● 220 …": the four types, always separated. */
function TypeSplit({ byType, testId }: { byType: Record<string, number>; testId?: string }) {
  return (
    <span className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5" data-testid={testId}>
      {ASSET_TYPES.map((t) => (
        <span key={t.key} className="inline-flex items-center gap-1" title={t.label} data-type-count={byType[t.key] ?? 0}>
          <TypeDot type={t.key} />
          {formatCount(byType[t.key] ?? 0)}
        </span>
      ))}
    </span>
  );
}

// ------------------------------------------------------------------ KPIs

type KpiProps = { summary: ReturnType<typeof useAssetSummary>; reuse: ReturnType<typeof useReuseRatio> };

export function AssetKpis({ summary, reuse }: KpiProps) {
  const s = summary.data?.data;
  const r = reuse.data?.data.overall;
  const state = cardState(summary, false);
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5" data-testid="kpis">
      <MetricCard title="Total assets" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="total" data-value={s.total_active}>
                  {formatCount(s.total_active)}
                </span>
              </KpiValue>
              <KpiNote>
                <TypeSplit byType={s.active_by_type} testId="total-split" />
              </KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Created in period" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatCount(sum(s.created_in_period_by_type))}</KpiValue>
              <KpiNote>
                <TypeSplit byType={s.created_in_period_by_type} />
              </KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Modified in period" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatCount(sum(s.modified_in_period_by_type))}</KpiValue>
              <KpiNote>
                <TypeSplit byType={s.modified_in_period_by_type} />
              </KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Stale assets" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="stale" data-value={sum(s.stale_by_type)}>
                  {formatCount(sum(s.stale_by_type))}
                </span>
              </KpiValue>
              <KpiNote>Not executed in {s.stale_days} days</KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Reuse ratio" state={cardState(reuse, false)}>
        {() =>
          r && (
            <>
              <KpiValue>{formatPct(r.reuse_ratio_pct)}</KpiValue>
              <KpiNote>
                {formatCount(r.tests_and_scenarios_using_reusables)} of {formatCount(r.tests_and_scenarios_known)} tests and scenarios
              </KpiNote>
            </>
          )
        }
      </MetricCard>
    </div>
  );
}

// ------------------------------------------------------------------ assets over time

function toBars(points: readonly TypedPoint[], granularity: "week" | "month" = "month"): TypedBar[] {
  return points.map((p) => ({
    key: p.bucket_start,
    label: granularity === "week" ? formatBucket(p.bucket_start) : formatMonth(p.bucket_start),
    heading:
      granularity === "week"
        ? `Week of ${formatBucketRange(p.bucket_start, p.bucket_end)}`
        : `${formatMonth(p.bucket_start)}${p.partial ? ` (${formatBucketRange(p.bucket_start, p.bucket_end)})` : ""}`,
    values: p.by_type,
    partial: p.partial,
    partialNote: partialReason(p.bucket_end),
  }));
}

type OverTimeProps = { query: ReturnType<typeof useAssetTimeseries>; mode: AssetsMode; onMode: (m: AssetsMode) => void };

export function AssetsOverTimeCard({ query, mode, onMode }: OverTimeProps) {
  const data = query.data?.data;
  const points = data?.mode === mode ? data.points : [];
  const stale = data !== undefined && data.mode !== mode;
  const last = points.at(-1);
  const granularity = data?.granularity ?? "month";
  const state = stale ? ({ status: "loading" } as const) : cardState(query, points.length === 0 && "No assets in this period.");
  return (
    <ChartCard
      title="Assets over time"
      aside={
        <>
          {mode === "cumulative" && last && (
            <span className="text-[13px] text-muted" data-testid="cumulative-last" data-total={last.total}>
              {formatExact(last.total)} active now{granularity === "week" ? " · weekly" : ""}
            </span>
          )}
          {mode === "monthly" && data && (
            <span className="text-[13px] text-muted">{formatExact(points.reduce((a, p) => a + p.total, 0))} created in the range</span>
          )}
          <SegmentedControl label="Mode" size="sm" segments={MODES} value={mode} onSelect={onMode} />
        </>
      }
      state={state}
      height={220}
      legend={TYPE_LEGEND}
    >
      {() =>
        mode === "cumulative" ? (
          <TypedAreaChart points={toBars(points, granularity)} series={TYPE_SERIES} />
        ) : (
          <TypedBarChart bars={toBars(points)} series={TYPE_SERIES} />
        )
      }
    </ChartCard>
  );
}

// ------------------------------------------------------------------ creation by user and project

type CreatorRow = { key: string; user: string; total: number; cells: Map<number, CreatorCell> };

export function CreationCard({ query }: { query: ReturnType<typeof useAssetsByCreator> }) {
  const data = query.data?.data;
  const { rows, projects } = useMemo(() => {
    const cells = data ?? [];
    const projectMap = new Map<number, { code: string; name: string }>();
    const byUser = new Map<string, CreatorRow>();
    for (const c of cells) {
      projectMap.set(c.project_id, { code: c.project_code, name: c.project_name });
      const key = String(c.user_id ?? "unknown");
      const row = byUser.get(key) ?? { key, user: c.user_name ?? "Unknown user", total: 0, cells: new Map() };
      row.total += c.total;
      row.cells.set(c.project_id, c);
      byUser.set(key, row);
    }
    return {
      rows: [...byUser.values()].sort((a, b) => b.total - a.total),
      projects: [...projectMap.entries()].sort((a, b) => a[1].name.localeCompare(b[1].name)),
    };
  }, [data]);
  const state = cardState(query, rows.length === 0 && "No assets were created in this period.");

  const columns: Column<CreatorRow>[] = [
    { key: "user", header: "User", render: (r) => <span className="whitespace-nowrap font-medium">{r.user}</span>, sortValue: (r) => r.user },
    ...projects.map(
      ([id, { code, name }]): Column<CreatorRow> => ({
        key: `p${id}`,
        header: <span title={name}>{code}</span>,
        align: "right",
        sortValue: (r) => r.cells.get(id)?.total ?? 0,
        render: (r) => {
          const cell = r.cells.get(id);
          if (!cell) return <span className="text-neutral">·</span>;
          return (
            <HoverTip
              label={`${r.user}, ${name}: ${cell.total} assets`}
              content={
                <>
                  <span className="block">
                    {r.user} · {name}
                  </span>
                  {ASSET_TYPES.map((t) => (
                    <span key={t.key} className="flex items-center justify-between gap-3">
                      <span className="flex items-center gap-1.5">
                        <TypeDot type={t.key} />
                        {t.label}
                      </span>
                      {formatExact(cell.by_type[t.key] ?? 0)}
                    </span>
                  ))}
                </>
              }
            >
              <span className="tabular-nums underline decoration-border decoration-dotted underline-offset-4">{formatCount(cell.total)}</span>
            </HoverTip>
          );
        },
      }),
    ),
    { key: "total", header: "Total", align: "right", render: (r) => <span className="font-semibold">{formatCount(r.total)}</span>, sortValue: (r) => r.total },
  ];

  return (
    <DataTable
      title="Creation by user and project"
      actions={<span className="text-[12px] text-muted">Assets created in the period · hover a number for the type split</span>}
      caption="Assets created per user and project"
      columns={columns}
      rows={rows}
      rowKey={(r) => r.key}
      state={state}
      defaultSort={{ key: "total", dir: "desc" }}
      skeletonRows={6}
      dense
    />
  );
}

// ------------------------------------------------------------------ velocity

type VelocityProps = { query: ReturnType<typeof useAssetVelocity>; sprintDays: number; onSprintDays: (d: number) => void };

export function VelocityCard({ query, sprintDays, onSprintDays }: VelocityProps) {
  const v = query.data?.data;
  const sprints = v?.sprints ?? [];
  const bars: TypedBar[] = sprints.map((s) => ({
    key: s.bucket_start,
    label: formatBucketRange(s.bucket_start, s.bucket_end).replace(/, \d{4}$/, ""),
    heading: formatBucketRange(s.bucket_start, s.bucket_end),
    values: { per_person: s.per_person ?? 0 },
    partial: s.partial,
    partialNote: `${partialReason(s.bucket_end)} · left out of the average`,
    extra: [
      { label: "Assets created", value: formatExact(s.total) },
      { label: "People creating", value: formatExact(s.creators) },
    ],
  }));
  const state = cardState(query, sprints.every((s) => s.total === 0) && "No assets were created in this period.");
  const avg = v?.avg_per_person_per_sprint ?? null;
  return (
    <Card className="flex flex-col">
      <header className="mb-1 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-semibold leading-6 text-text">Build velocity</h2>
          <p className="text-[12px] text-muted">
            Assets per person per sprint{avg !== null ? ` · average ${avg.toFixed(1)}` : ""}
          </p>
        </div>
        <NumberField label="Sprint length" value={sprintDays} min={1} max={90} suffix="days" onCommit={onSprintDays} width={64} />
      </header>
      <div style={{ height: 200 }}>
        <StateBody state={state} skeleton={<Skeleton className="h-full w-full" />}>
          {() => (
            <TypedBarChart
              bars={bars}
              series={[{ key: "per_person", label: "Per person", color: "var(--asset-test)" }]}
              reference={avg !== null ? { value: avg, label: "avg" } : null}
              format={(n) => n.toFixed(1)}
            />
          )}
        </StateBody>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ reuse + maintenance

export function ReuseCard({ query }: { query: ReturnType<typeof useReuseRatio> }) {
  const data = query.data?.data;
  const rows = data?.per_project ?? [];
  const max = Math.max(0, ...rows.map((r) => r.reuse_ratio_pct ?? 0));
  return (
    <Card>
      <h2 className="text-[15px] font-semibold leading-6 text-text">Reuse ratio</h2>
      <StateBody state={cardState(query, false)} skeleton={<Skeleton className="h-32 w-full" />}>
        {() =>
          data && (
            <>
              <p className="mt-1 text-[32px] font-bold leading-10 tracking-[-0.01em] text-text" data-testid="reuse-overall">
                {formatPct(data.overall.reuse_ratio_pct)}
              </p>
              <p className="mt-1 text-[13px] text-muted">
                Share of active tests and scenarios that use at least one reusable action; ones where ACCELQ doesn&apos;t say are left out
                ({formatCount(data.overall.tests_and_scenarios_unknown)} now).
              </p>
              <ul className="mt-3 divide-y divide-border border-t border-border text-[13px]">
                {rows.map((r) => (
                  <li key={r.project_id} className="flex items-center justify-between gap-3 py-1.5">
                    <span className="font-medium text-text">{r.project_code}</span>
                    <span className="flex items-center gap-3 text-muted">
                      {formatCount(r.tests_and_scenarios_using_reusables)} of {formatCount(r.tests_and_scenarios_known)}
                      <RateBar value={r.reuse_ratio_pct} max={max} width={64} color="var(--accent)" />
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )
        }
      </StateBody>
    </Card>
  );
}

export function MaintenanceCard({ query }: { query: ReturnType<typeof useAssetMaintenance> }) {
  const data = query.data?.data;
  const points = data?.points ?? [];
  const state = cardState(query, points.every((p) => p.total === 0) && "No assets were modified in this period.");
  return (
    <ChartCard
      title="Maintenance"
      aside={<span className="text-[13px] text-muted">Assets modified per month</span>}
      state={state}
      height={180}
      legend={
        <div className="space-y-1.5">
          {TYPE_LEGEND}
          {data && !data.self_healing_available && (
            <p className="text-center text-[12px] text-muted" data-testid="self-healing-note">
              Self-healing events aren&apos;t available from the ACCELQ API yet.
            </p>
          )}
        </div>
      }
    >
      {() => <TypedBarChart bars={toBars(points)} series={TYPE_SERIES} />}
    </ChartCard>
  );
}

// ------------------------------------------------------------------ stale assets

type StaleProps = {
  query: ReturnType<typeof useStaleAssets>;
  params: AssetsParams;
  /** Effective N (URL override or Settings). */
  days: number | undefined;
  settingsDays: number | undefined;
  onParams: (patch: Partial<AssetsParams>) => void;
};

export function StaleCard({ query, params, days, settingsDays, onParams }: StaleProps) {
  const data = query.data?.data;
  const state = cardState(query, data?.total_stale === 0 && `No assets are stale at ${days ?? "this many"} days.`);
  const columns: Column<StaleAsset>[] = [
    {
      key: "name",
      header: "Asset",
      sortable: true,
      render: (a) => (
        <span className="block min-w-0">
          <span className="block max-w-[340px] truncate font-medium" title={a.name}>
            {a.name}
          </span>
          <span className="text-[12px] text-muted">{a.accelq_asset_id}</span>
        </span>
      ),
    },
    {
      key: "type",
      header: "Type",
      sortable: true,
      render: (a) => (
        <span className="inline-flex items-center gap-1.5 whitespace-nowrap" data-asset-type={a.asset_type}>
          <TypeDot type={a.asset_type} />
          {ASSET_TYPE_LABEL[a.asset_type]}
        </span>
      ),
    },
    { key: "project", header: "Project", sortable: true, render: (a) => <span className="whitespace-nowrap">{a.project_name}</span> },
    { key: "created_by", header: "Created by", sortable: true, render: (a) => a.created_by ?? <span className="text-muted">Unknown</span> },
    {
      key: "last_executed",
      header: "Last executed",
      sortable: true,
      render: (a) =>
        a.last_executed_at ? <span className="whitespace-nowrap">{formatDateTime(a.last_executed_at)}</span> : <span className="text-muted">Never</span>,
    },
    {
      key: "days",
      header: "Days since",
      align: "right",
      render: (a) => (a.days_since_executed === null ? <span className="text-muted">—</span> : formatCount(a.days_since_executed)),
    },
  ];
  return (
    <DataTable
      title="Stale assets"
      actions={
        <div className="flex items-start gap-4">
          {data && (
            <span className="pt-6 text-[13px] text-muted" data-testid="stale-total" data-total={data.total_stale}>
              {formatExact(data.total_stale)} stale
            </span>
          )}
          {days !== undefined && (
            <NumberField
              label="Stale after"
              value={days}
              min={1}
              max={3650}
              suffix="days"
              width={72}
              onCommit={(v) => onParams({ staleDays: v === settingsDays ? null : v, stalePage: 1 })}
            />
          )}
        </div>
      }
      caption="Active assets not executed in the chosen number of days, never executed first"
      columns={columns}
      rows={data?.items ?? []}
      rowKey={(a) => a.id}
      state={state}
      sort={staleSortToTable(params.staleSort)}
      onSortChange={(s) => onParams({ staleSort: staleSortFromTable(s), stalePage: 1 })}
      skeletonRows={8}
      dense
      footer={
        data && (
          <Pagination
            page={data.page}
            pageSize={STALE_PAGE_SIZE}
            total={data.total_stale}
            noun="assets"
            onPage={(p) => onParams({ stalePage: p })}
          />
        )
      }
    />
  );
}
