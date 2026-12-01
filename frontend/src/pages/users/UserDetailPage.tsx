import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../../api/client";
import { useFilterOptions, useUserActivity, useUserDetail } from "../../api/queries";
import type { RecentExecution, UserActivityPoint, UserProjectActivity } from "../../api/types";
import { BarList } from "../../components/BarList";
import { Card, StateBody } from "../../components/Card";
import { ChartCard } from "../../components/ChartCard";
import { TypedBarChart, type ChartSeries } from "../../components/charts/TypedBarChart";
import { DataTable, type Column } from "../../components/DataTable";
import { Legend } from "../../components/Legend";
import { Skeleton } from "../../components/Skeleton";
import { SourceBanner } from "../../components/SourceBanner";
import { rangeDays, writeFilters, type Filters } from "../../filters/filters";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { ASSET_TYPES } from "../../lib/assetTypes";
import { cardState } from "../../lib/cardState";
import { formatBucket, formatBucketRange, formatCount, formatDateTime, formatDaysAgo, humanize, partialReason } from "../../lib/format";
import { useNow } from "../../lib/useNow";

const ACTIVITY_SERIES: readonly ChartSeries[] = [
  { key: "create", label: "Create", color: "var(--activity-create)" },
  { key: "edit", label: "Edit", color: "var(--activity-edit)" },
  { key: "execute", label: "Execute", color: "var(--activity-execute)" },
  { key: "login", label: "Login", color: "var(--activity-login)" },
];

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="truncate text-[14px] text-text">{children}</dd>
    </div>
  );
}

/** Executions URL for a project or job, keeping the date range. */
function executionsLink(filters: Filters, patch: Partial<Filters>): string {
  const scoped: Filters = { ...filters, project_ids: [], job_ids: [], environments: [], browsers: [], os: [], ...patch };
  return `/executions?${writeFilters(scoped).toString()}`;
}

export function UserDetailPage() {
  const { userId } = useParams();
  const { search } = useLocation();
  const navigate = useNavigate();
  const now = useNow();
  const { filters } = useFilters();
  const id = Number(userId);
  const valid = Number.isInteger(id) && id > 0 ? id : 0;
  const granularity = rangeDays(filters) <= 31 ? "day" : "week";

  const detail = useUserDetail(valid, filters);
  const activity = useUserActivity(valid, filters, granularity);
  const options = useFilterOptions(filters.tenant_id);
  const metas = [detail.data?.meta, activity.data?.meta];
  useReportPageMeta(metas);

  const u = detail.data?.data;
  const projectName = new Map((options.data?.data.projects ?? []).map((p) => [p.id, p.name]));
  const notFound = detail.error instanceof ApiError && detail.error.status === 404;
  const headerState = notFound ? { status: "empty" as const, reason: `User ${userId ?? ""} was not found.` } : cardState(detail, false);

  const points = activity.data?.data.points ?? [];
  const totalEvents = points.reduce((sum, p) => sum + p.total, 0);
  const bars = points.map((p: UserActivityPoint) => ({
    key: p.bucket_start,
    label: formatBucket(p.bucket_start),
    heading: formatBucketRange(p.bucket_start, p.bucket_end),
    values: p.by_type,
    partial: p.partial,
    partialNote: partialReason(p.bucket_end),
  }));
  const activityState = cardState(activity, totalEvents === 0 && "No activity in this period.");

  const projectColumns: Column<UserProjectActivity>[] = [
    { key: "project", header: "Project", render: (p) => <span className="whitespace-nowrap font-medium">{p.project_name}</span>, sortValue: (p) => p.project_name },
    { key: "events", header: "Events", align: "right", render: (p) => formatCount(p.events), sortValue: (p) => p.events },
    { key: "creates", header: "Creates", align: "right", render: (p) => formatCount(p.creates), sortValue: (p) => p.creates },
    { key: "edits", header: "Edits", align: "right", render: (p) => formatCount(p.edits), sortValue: (p) => p.edits },
    { key: "executes", header: "Executes", align: "right", render: (p) => formatCount(p.executes), sortValue: (p) => p.executes },
  ];

  const runColumns: Column<RecentExecution>[] = [
    { key: "when", header: "When", render: (r) => <span className="whitespace-nowrap">{formatDateTime(r.occurred_at)}</span> },
    {
      key: "project",
      header: "Project",
      render: (r) => (r.project_id !== null ? (projectName.get(r.project_id) ?? r.project_id) : "—"),
    },
    {
      key: "job",
      header: "Job",
      render: (r) =>
        r.job_id !== null ? (
          <Link
            to={executionsLink(filters, { job_ids: [r.job_id] })}
            className="font-medium text-accent underline-offset-2 hover:underline"
            onClick={(e) => e.stopPropagation()}
          >
            {r.job_name ?? r.entity_id}
          </Link>
        ) : (
          <span className="text-muted">{r.entity_id ?? "Unknown"}</span>
        ),
    },
  ];

  return (
    <div className="space-y-3">
      <Link
        to={{ pathname: "/users", search }}
        className="inline-flex items-center gap-1.5 text-[14px] font-medium text-text hover:underline"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
        Back to User Activity
      </Link>
      <SourceBanner metas={metas} />

      <Card>
        <StateBody state={headerState} skeleton={<Skeleton className="h-16 w-full" />}>
          {() =>
            u && (
              <>
                <h2 className="mb-3 text-[18px] font-semibold leading-7 text-text" data-testid="user-name">
                  {u.name ?? `User ${u.user_id}`}
                </h2>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-3 md:grid-cols-4 xl:grid-cols-7">
                  <Field label="Role">{u.role ? humanize(u.role) : "—"}</Field>
                  <Field label="Email">{u.email ?? "—"}</Field>
                  <Field label="Last active">
                    {u.last_active_at ? (
                      <span title={formatDateTime(u.last_active_at)}>{formatDaysAgo(u.last_active_at, now)}</span>
                    ) : (
                      <span className="text-muted">Never</span>
                    )}
                  </Field>
                  <Field label="ACCELQ user">{u.accelq_user_id}</Field>
                  <Field label="Events in period">{formatCount(totalEvents)}</Field>
                  <Field label="Runs triggered">{formatCount(u.runs_triggered)}</Field>
                  <Field label="Assets created">{formatCount(u.assets_created_total)}</Field>
                </dl>
              </>
            )
          }
        </StateBody>
      </Card>

      <ChartCard
        title="Activity over time"
        aside={<span className="text-[13px] text-muted">Per {granularity}</span>}
        state={activityState}
        height={200}
        legend={<Legend items={ACTIVITY_SERIES.map((s) => ({ label: s.label, color: s.color }))} />}
      >
        {() => <TypedBarChart bars={bars} series={ACTIVITY_SERIES} />}
      </ChartCard>

      <div className="grid grid-cols-1 items-start gap-3 xl:grid-cols-2">
        <DataTable
          title="Projects they work in"
          actions={<span className="text-[12px] text-muted">Click a project to see its executions</span>}
          caption="The user's activity per project in the period"
          columns={projectColumns}
          rows={u?.projects ?? []}
          rowKey={(p) => p.project_id}
          state={cardState(detail, (u?.projects.length ?? 0) === 0 && "No project activity in this period.")}
          defaultSort={{ key: "events", dir: "desc" }}
          onRowClick={(p) => navigate(executionsLink(filters, { project_ids: [p.project_id] }))}
          rowLabel={(p) => `${p.project_name}: open executions`}
          skeletonRows={3}
        />
        <Card>
          <header className="mb-2 flex items-center justify-between">
            <h2 className="text-[15px] font-semibold leading-6 text-text">Assets they created</h2>
            <span className="text-[12px] text-muted">All time</span>
          </header>
          <StateBody state={cardState(detail, u?.assets_created_total === 0 && "No assets created.")} skeleton={<Skeleton className="h-24 w-full" />}>
            {() =>
              u && (
                <BarList
                  label="Assets created by type"
                  valueHeaders={["Assets"]}
                  rows={ASSET_TYPES.map((t) => ({
                    key: t.key,
                    label: t.label,
                    segments: [{ label: t.label, value: u.assets_created_by_type[t.key] ?? 0, color: t.color }],
                    values: [formatCount(u.assets_created_by_type[t.key] ?? 0)],
                  }))}
                  compact
                />
              )
            }
          </StateBody>
        </Card>
      </div>

      <DataTable
        title="Runs they triggered"
        actions={<span className="text-[12px] text-muted">Triggered runs are derived from execute activity events</span>}
        caption="Most recent runs this user triggered"
        columns={runColumns}
        rows={u?.recent_runs_triggered ?? []}
        rowKey={(r) => `${r.occurred_at}-${r.entity_id ?? ""}`}
        state={cardState(detail, (u?.recent_runs_triggered.length ?? 0) === 0 && "No runs triggered in this period.")}
        skeletonRows={5}
        footer={
          u && u.runs_triggered > u.recent_runs_triggered.length ? (
            <span className="text-[13px] text-muted">
              Showing the latest {u.recent_runs_triggered.length} of {formatCount(u.runs_triggered)}
            </span>
          ) : undefined
        }
        dense
      />
    </div>
  );
}
