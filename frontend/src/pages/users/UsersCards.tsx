import { Copy } from "lucide-react";
import { useState } from "react";

import type { useActiveUsers, useDormantUsers, useLeaderboard, useUserHeatmap, useUsersSummary, ActivityFilter } from "../../api/queries";
import type { DormantUser, LeaderboardEntry } from "../../api/types";
import { ChartCard } from "../../components/ChartCard";
import { ActiveUsersChart, type ActiveKey } from "../../components/charts/ActiveUsersChart";
import { DataTable, type Column } from "../../components/DataTable";
import { Heatmap } from "../../components/Heatmap";
import { Card, StateBody } from "../../components/Card";
import { KpiNote, KpiValue } from "../../components/Kpi";
import { MetricCard } from "../../components/MetricCard";
import { NumberField } from "../../components/NumberField";
import { SegmentedControl } from "../../components/SegmentedControl";
import { SeriesChips } from "../../components/SeriesChips";
import { Skeleton } from "../../components/Skeleton";
import { Toggle } from "../../components/Toggle";
import { cardState } from "../../lib/cardState";
import { formatCount, formatDateTime, formatDay, formatDaysAgo, formatExact, formatPct, humanize } from "../../lib/format";
import { useToast } from "../../lib/toast";
import { useNow } from "../../lib/useNow";
import { ACTIVITY_FILTERS } from "./params";

// ------------------------------------------------------------------ KPIs

export function UsersKpis({ query }: { query: ReturnType<typeof useUsersSummary> }) {
  const s = query.data?.data;
  const state = cardState(query, false);
  const asOf = s ? formatDay(s.as_of) : "";
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5" data-testid="kpis">
      <MetricCard title="Active users (MAU)" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="mau" data-value={s.mau}>
                  {formatCount(s.mau)}
                </span>
              </KpiValue>
              <KpiNote>Active in the 30 days to {asOf}</KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Weekly active (WAU)" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatCount(s.wau)}</KpiValue>
              <KpiNote>Active in the last 7 days</KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Daily active (DAU)" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>{formatCount(s.dau)}</KpiValue>
              <KpiNote>On {asOf}</KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Dormant users" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="dormant">{formatCount(s.dormant_users)}</span>
              </KpiValue>
              <KpiNote>Inactive for {s.dormant_days}+ days</KpiNote>
            </>
          )
        }
      </MetricCard>
      <MetricCard title="Licence utilisation" state={state}>
        {() =>
          s && (
            <>
              <KpiValue>
                <span data-kpi="licence" data-numerator={s.mau} data-denominator={s.total_users}>
                  {formatCount(s.mau)}
                  <span className="text-[20px] font-semibold text-muted"> of {formatCount(s.total_users)}</span>
                </span>
              </KpiValue>
              <KpiNote>{formatPct(s.licence_utilisation_pct)} of users active in 30 days</KpiNote>
            </>
          )
        }
      </MetricCard>
    </div>
  );
}

// ------------------------------------------------------------------ active users over time

const ACTIVE_SERIES: readonly { key: ActiveKey; label: string; color: string }[] = [
  { key: "dau", label: "DAU", color: "var(--activity-execute)" },
  { key: "wau", label: "WAU", color: "var(--activity-edit)" },
  { key: "mau", label: "MAU", color: "var(--activity-create)" },
];

export function ActiveUsersCard({ query }: { query: ReturnType<typeof useActiveUsers> }) {
  const [visible, setVisible] = useState<ReadonlySet<ActiveKey>>(new Set<ActiveKey>(["dau", "wau", "mau"]));
  const points = query.data?.data ?? [];
  const state = cardState(query, points.length === 0 && "No activity in this period.");
  const toggle = (key: ActiveKey) =>
    setVisible((cur) => {
      const next = new Set(cur);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  return (
    <ChartCard
      title="Active users over time"
      aside={<SeriesChips label="Series" series={ACTIVE_SERIES} visible={visible} onToggle={toggle} />}
      state={state}
      height={200}
    >
      {() => <ActiveUsersChart points={points} series={ACTIVE_SERIES} visible={visible} />}
    </ChartCard>
  );
}

// ------------------------------------------------------------------ heatmap

type HeatmapCardProps = {
  query: ReturnType<typeof useUserHeatmap>;
  activity: ActivityFilter;
  onActivity: (a: ActivityFilter) => void;
  onCell: (userId: number, projectId: number) => void;
};

export function HeatmapCard({ query, activity, onActivity, onCell }: HeatmapCardProps) {
  const data = query.data?.data;
  const counts = new Map((data?.cells ?? []).map((c) => [`${c.user_id}:${c.project_id}`, c.count]));
  const noun = activity === "all" ? "activities" : `${activity} events`;
  const state = cardState(query, data?.cells.length === 0 && `No ${noun} in this period.`);
  return (
    <Card>
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">Activity by user and project</h2>
        <div className="flex items-center gap-3">
          {data && (
            <span className="text-[13px] text-muted" data-testid="heatmap-total" data-total={data.total_events}>
              {formatExact(data.total_events)} {noun}
            </span>
          )}
          <SegmentedControl label="Activity type" size="sm" segments={ACTIVITY_FILTERS} value={activity} onSelect={onActivity} />
        </div>
      </header>
      <StateBody state={state} skeleton={<Skeleton className="h-56 w-full" />}>
        {() =>
          data && (
            <Heatmap
              label="Activity count per user and project"
              rowHeader="User"
              rows={data.users.map((u) => ({ id: u.id, label: u.name ?? `User ${u.id}` }))}
              columns={data.projects.map((p) => ({ id: p.id, label: p.name }))}
              value={(u, p) => counts.get(`${u}:${p}`) ?? 0}
              tooltip={(u, p, n) => (
                <>
                  <span className="block">{u.label}</span>
                  <span className="block opacity-80">{p.label}</span>
                  <span className="block">
                    {formatExact(n)} {noun}
                  </span>
                </>
              )}
              onCellClick={(u, p) => onCell(u.id, p.id)}
              cellActionLabel={(u, p, n) => `${u.label}, ${p.label}: ${n} ${noun}. Open ${u.label}'s activity in ${p.label}`}
            />
          )
        }
      </StateBody>
    </Card>
  );
}

// ------------------------------------------------------------------ leaderboard

function LastActive({ iso, now }: { iso: string | null; now: number }) {
  if (!iso) return <span className="text-muted">Never</span>;
  return (
    <span className="whitespace-nowrap" title={formatDateTime(iso)}>
      {formatDaysAgo(iso, now)}
    </span>
  );
}

export function LeaderboardCard({ query, onOpen }: { query: ReturnType<typeof useLeaderboard>; onOpen: (userId: number) => void }) {
  const now = useNow();
  const rows = query.data?.data ?? [];
  const rank = new Map(rows.map((r, i) => [r.user_id, i + 1]));
  const state = cardState(query, rows.length === 0 && "No users yet.");
  // Two-line headers keep the numeric columns narrow enough for the half-width card.
  const num = (key: keyof LeaderboardEntry, header: string, get: (r: LeaderboardEntry) => number): Column<LeaderboardEntry> => ({
    key,
    header: (
      <span className="inline-block text-right leading-4">
        {header.split("|").map((part) => (
          <span key={part} className="block">
            {part}
          </span>
        ))}
      </span>
    ),
    align: "right",
    render: (r) => formatCount(get(r)),
    sortValue: get,
  });
  const columns: Column<LeaderboardEntry>[] = [
    { key: "rank", header: "#", align: "right", render: (r) => <span className="text-muted">{rank.get(r.user_id)}</span>, sortValue: (r) => rank.get(r.user_id) ?? 0 },
    {
      key: "user",
      header: "User",
      render: (r) => (
        <span className="block whitespace-nowrap">
          <span className="font-medium">{r.name ?? `User ${r.user_id}`}</span>
          <span className="block text-[12px] text-muted">{r.role ? humanize(r.role) : "—"}</span>
        </span>
      ),
      sortValue: (r) => r.name,
    },
    num("tests_created", "Tests|created", (r) => r.tests_created),
    num("tests_edited", "Tests|edited", (r) => r.tests_edited),
    num("jobs_triggered", "Jobs|triggered", (r) => r.jobs_triggered),
    num("executes", "Execu-|tions", (r) => r.executes),
    {
      key: "last_active",
      header: "Last active",
      render: (r) => <LastActive iso={r.last_active_at} now={now} />,
      sortValue: (r) => (r.last_active_at ? Date.parse(r.last_active_at) : null),
    },
  ];
  return (
    <DataTable
      title="Leaderboard"
      actions={<span className="text-[12px] text-muted">In the selected period · click a user for details</span>}
      caption="Users ranked by activity in the period"
      columns={columns}
      rows={rows}
      rowKey={(r) => r.user_id}
      state={state}
      defaultSort={{ key: "rank", dir: "asc" }}
      onRowClick={(r) => onOpen(r.user_id)}
      rowLabel={(r) => `${r.name ?? r.user_id}: open activity`}
      skeletonRows={8}
      dense
    />
  );
}

// ------------------------------------------------------------------ dormant users

type DormantCardProps = {
  query: ReturnType<typeof useDormantUsers>;
  days: number;
  neverActive: boolean;
  onDays: (days: number) => void;
  onNeverActive: (on: boolean) => void;
  onOpen: (userId: number) => void;
};

export function DormantCard({ query, days, neverActive, onDays, onNeverActive, onOpen }: DormantCardProps) {
  const toast = useToast();
  const now = useNow();
  const users = query.data?.data.users ?? [];
  const empty = neverActive ? "Every user has been active at least once." : `Everyone has been active in the last ${days} days.`;
  const state = cardState(query, users.length === 0 && empty);
  const emails = users.map((u) => u.email).filter((e): e is string => Boolean(e));

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(emails.join(", "));
      toast(`Copied ${emails.length} email${emails.length === 1 ? "" : "s"}`);
    } catch {
      toast("Couldn't copy the emails");
    }
  };

  const columns: Column<DormantUser>[] = [
    {
      key: "user",
      header: "User",
      render: (u) => <span className="whitespace-nowrap font-medium">{u.name ?? `User ${u.user_id}`}</span>,
      sortValue: (u) => u.name,
    },
    { key: "role", header: "Role", render: (u) => (u.role ? humanize(u.role) : "—"), sortValue: (u) => u.role },
    {
      key: "email",
      header: "Email",
      render: (u) => (
        <span className="block max-w-[190px] truncate text-muted" title={u.email ?? undefined}>
          {u.email ?? "—"}
        </span>
      ),
      sortValue: (u) => u.email,
    },
    {
      key: "last_active",
      header: "Last active",
      render: (u) => <LastActive iso={u.last_active_at} now={now} />,
      sortValue: (u) => (u.last_active_at ? Date.parse(u.last_active_at) : null),
    },
  ];

  return (
    <Card padded={false} className="overflow-hidden">
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 pt-3">
        <div>
          <h2 className="text-[15px] font-semibold leading-6 text-text">Dormant users (licence utilisation)</h2>
          <p className="text-[12px] text-muted" data-testid="dormant-count" data-count={users.length}>
            {query.data ? `${formatCount(users.length)} users could free a licence` : " "}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void copy()}
          disabled={emails.length === 0}
          className="inline-flex h-8 items-center gap-1.5 rounded border border-border bg-surface px-2.5 text-[13px] font-medium text-text hover:bg-subtle disabled:cursor-not-allowed disabled:text-neutral"
        >
          <Copy className="h-4 w-4" aria-hidden />
          Copy emails
        </button>
      </header>
      <div className="flex flex-wrap items-end gap-x-5 px-4 pt-2">
        <NumberField label="Inactive for" value={days} min={1} max={3650} suffix="days" onCommit={onDays} width={72} />
        <div className="pb-5">
          <Toggle label="Never active" checked={neverActive} onChange={onNeverActive} />
        </div>
      </div>
      <div className="border-t border-border [&>section]:rounded-none [&>section]:border-0">
        <DataTable
          caption="Users with no activity in the chosen number of days"
          columns={columns}
          rows={users}
          rowKey={(u) => u.user_id}
          state={state}
          defaultSort={{ key: "last_active", dir: "asc" }}
          onRowClick={(u) => onOpen(u.user_id)}
          rowLabel={(u) => `${u.name ?? u.user_id}: open activity`}
          skeletonRows={5}
          dense
        />
      </div>
    </Card>
  );
}
