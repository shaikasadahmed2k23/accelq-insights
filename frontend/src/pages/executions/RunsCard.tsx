import { X } from "lucide-react";
import { useMemo } from "react";

import { useRuns } from "../../api/queries";
import type { RunListItem } from "../../api/types";
import { DataTable, type Column } from "../../components/DataTable";
import { Pagination } from "../../components/Pagination";
import { StatusPill } from "../../components/StatusPill";
import type { Filters } from "../../filters/filters";
import { cardState } from "../../lib/cardState";
import { formatCount, formatDateTime, formatDuration, formatExact, humanize } from "../../lib/format";
import { RUNS_PAGE_SIZE, sortFromTable, sortToTable, type ExecutionsParams } from "./params";

export const RUNS_ANCHOR = "runs";

function Counts({ run }: { run: RunListItem }) {
  return (
    <span className="whitespace-nowrap">
      {formatCount(run.pass_count)}
      <span className="text-neutral"> / </span>
      <span className={run.fail_count > 0 ? "font-semibold text-fail" : ""}>{formatCount(run.fail_count)}</span>
      <span className="text-neutral"> / </span>
      <span className="text-muted">{formatCount(run.not_run_count)}</span>
    </span>
  );
}

/** Job names repeat the project ("Payments Portal - Sanity"); the Project column already shows it. */
function jobLabel(run: RunListItem): string {
  const name = run.job_name ?? "";
  const prefix = `${run.project_name} - `;
  return name.startsWith(prefix) ? name.slice(prefix.length) : name;
}

const truncate = (text: string, width: string) => (
  <span className={`block ${width} truncate`} title={text}>
    {text}
  </span>
);

const COLUMNS: Column<RunListItem>[] = [
  {
    key: "started_at",
    header: "Started at",
    sortable: true,
    render: (r) => <span className="whitespace-nowrap">{formatDateTime(r.started_at)}</span>,
  },
  { key: "project", header: "Project", sortable: true, render: (r) => <span className="whitespace-nowrap">{r.project_name}</span> },
  {
    key: "job",
    header: "Job / Suite",
    sortable: true,
    render: (r) => (r.job_name ? truncate(jobLabel(r), "max-w-[136px]") : <span className="text-muted">Ad-hoc</span>),
  },
  { key: "scenario", header: "Scenario", sortable: true, render: (r) => truncate(r.scenario_name, "max-w-[150px]") },
  { key: "environment", header: "Env", sortable: true, render: (r) => humanize(r.environment) },
  {
    key: "platform",
    header: "Browser / OS",
    sortable: true,
    render: (r) => (
      <span className="whitespace-nowrap">
        {r.browser} <span className="text-muted">· {r.os}</span>
      </span>
    ),
  },
  {
    key: "duration_seconds",
    header: "Duration",
    align: "right",
    sortable: true,
    render: (r) => <span className="whitespace-nowrap">{formatDuration(r.duration_seconds)}</span>,
  },
  {
    // Sorted by failures; pass and not run are shown alongside.
    key: "fail_count",
    header: "Pass / Fail / Not run",
    align: "right",
    sortable: true,
    render: (r) => <Counts run={r} />,
  },
  { key: "status", header: "Status", sortable: true, render: (r) => <StatusPill status={r.status} /> },
];

type RunsCardProps = {
  filters: Filters;
  params: ExecutionsParams;
  /** Test name for the drill-down chip, when known. */
  testName: string | null;
  onParams: (patch: Partial<ExecutionsParams>) => void;
  onOpenRun: (run: RunListItem) => void;
  onClearFilters: () => void;
};

export function RunsCard({ filters, params, testName, onParams, onOpenRun, onClearFilters }: RunsCardProps) {
  const query = useRuns(filters, {
    page: params.page,
    page_size: RUNS_PAGE_SIZE,
    sort: params.sort,
    ...(params.testCaseId !== null ? { test_case_id: params.testCaseId } : {}),
    ...(params.testStatus ? { test_status: params.testStatus } : {}),
  });
  const page = query.data?.data;
  const state = cardState(query, page?.total === 0 && "No runs match these filters", { label: "Clear filters", onClick: onClearFilters });
  const sort = useMemo(() => sortToTable(params.sort), [params.sort]);

  const testChip =
    params.testCaseId !== null ? (
      <span className="inline-flex h-7 items-center gap-1 rounded-full border border-border bg-subtle pl-2.5 pr-1 text-[12px] font-medium text-text">
        {params.testStatus === "fail" ? "Failed test: " : "Test: "}
        <span className="max-w-[260px] truncate">{testName ?? `#${params.testCaseId}`}</span>
        <button
          type="button"
          aria-label="Remove test filter"
          onClick={() => onParams({ testCaseId: null, testStatus: null, page: 1 })}
          className="rounded-full p-0.5 text-muted hover:bg-border hover:text-text"
        >
          <X className="h-3.5 w-3.5" aria-hidden />
        </button>
      </span>
    ) : null;

  return (
    <div id={RUNS_ANCHOR} className="scroll-mt-4">
      <DataTable
        title="Runs"
        actions={
          <>
            {testChip}
            {page && (
              <span data-testid="runs-total" data-total={page.total} className="text-[13px] text-muted">
                {formatExact(page.total)} runs
              </span>
            )}
          </>
        }
        caption="Runs matching the filters, newest first"
        columns={COLUMNS}
        rows={page?.items ?? []}
        rowKey={(r) => r.id}
        state={state}
        sort={sort}
        onSortChange={(next) => onParams({ sort: sortFromTable(next), page: 1 })}
        onRowClick={onOpenRun}
        rowLabel={(r) => `Run ${r.accelq_run_id}, ${r.scenario_name}: open details`}
        skeletonRows={10}
        dense
        footer={
          page && (
            <Pagination page={page.page} pageSize={page.page_size} total={page.total} noun="runs" onPage={(p) => onParams({ page: p })} />
          )
        }
      />
    </div>
  );
}
