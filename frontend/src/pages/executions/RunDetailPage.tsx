import { ArrowLeft, ChevronRight } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { ApiError } from "../../api/client";
import { useRun } from "../../api/queries";
import type { RunDetail, RunTestResult } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Card, StateBody } from "../../components/Card";
import { DataTable, type Column } from "../../components/DataTable";
import { Legend } from "../../components/Legend";
import { Skeleton } from "../../components/Skeleton";
import { StackedBar } from "../../components/StackedBar";
import { StatusPill, type PillStatus } from "../../components/StatusPill";
import { useReportPageMeta } from "../../filters/pageMeta";
import { useFilters } from "../../filters/useFilters";
import { cardState } from "../../lib/cardState";
import { EMPTY, formatCount, formatDateTime, formatDuration, formatPct, humanize } from "../../lib/format";

/** A test's final attempt, with its earlier attempts (retries) attached. */
type TestRow = RunTestResult & { attempts: RunTestResult[]; passedOnRetry: boolean };

const STATUS_RANK: Record<string, number> = { fail: 0, not_run: 1, skipped: 2, pass: 3 };
const TEST_STATUSES = new Set<string>(["pass", "fail", "not_run", "skipped"]);

function pill(status: string): ReactNode {
  return TEST_STATUSES.has(status) ? <StatusPill status={status as PillStatus} /> : <Badge>{status}</Badge>;
}

function groupAttempts(results: readonly RunTestResult[]): TestRow[] {
  const byTest = new Map<number, RunTestResult[]>();
  for (const r of results) byTest.set(r.test_case_id, [...(byTest.get(r.test_case_id) ?? []), r]);
  const rows: TestRow[] = [];
  for (const attempts of byTest.values()) {
    const ordered = [...attempts].sort((a, b) => a.retry_attempt - b.retry_attempt);
    const final = ordered.find((a) => a.is_final_attempt) ?? ordered[ordered.length - 1];
    if (!final) continue;
    const earlier = ordered.filter((a) => a !== final);
    rows.push({
      ...final,
      attempts: earlier,
      passedOnRetry: final.status === "pass" && earlier.some((a) => a.status !== "pass"),
    });
  }
  return rows;
}

/** First line always visible; longer messages (step detail, stack) expand in place. */
function FailureMessage({ message }: { message: string | null }) {
  if (!message) return <span className="text-muted">{EMPTY}</span>;
  const [firstLine = message, ...rest] = message.split("\n");
  if (rest.length === 0 && message.length <= 90) return <span>{message}</span>;
  return (
    <details className="group max-w-[440px]">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-text [&::-webkit-details-marker]:hidden">
        <ChevronRight aria-hidden className="h-3.5 w-3.5 shrink-0 text-muted transition-transform group-open:rotate-90" />
        <span className="truncate">{firstLine}</span>
      </summary>
      <pre className="mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap rounded border border-border bg-bg p-2 font-mono text-[12px] leading-5 text-text">
        {message}
      </pre>
    </details>
  );
}

const COLUMNS: Column<TestRow>[] = [
  {
    key: "test",
    header: "Test",
    width: "30%",
    render: (r) =>
      r.is_final_attempt ? (
        <span className="block">
          <span className="block max-w-[360px] truncate font-medium" title={r.test_name}>
            {r.test_name}
          </span>
          <span className="text-[12px] text-muted">{r.accelq_test_id}</span>
        </span>
      ) : (
        <span>Attempt {r.retry_attempt + 1}</span>
      ),
    sortValue: (r) => r.test_name,
  },
  {
    key: "status",
    header: "Status",
    width: "16%",
    render: (r) => (
      <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
        {pill(r.status)}
        {r.passedOnRetry && <Badge tone="outline">Passed on retry</Badge>}
      </span>
    ),
    sortValue: (r) => STATUS_RANK[r.status] ?? 9,
  },
  {
    key: "duration",
    header: "Duration",
    align: "right",
    width: "9%",
    render: (r) => formatDuration(r.duration_seconds),
    sortValue: (r) => r.duration_seconds,
  },
  {
    key: "attempt",
    header: "Attempt",
    width: "9%",
    render: (r) => (r.retry_attempt === 0 ? "First" : `Retry ${r.retry_attempt}`),
    sortValue: (r) => r.retry_attempt,
  },
  {
    key: "category",
    header: "Failure category",
    width: "13%",
    render: (r) => (r.failure_category ? humanize(r.failure_category.replace(/_/g, " ")) : <span className="text-muted">{EMPTY}</span>),
    sortValue: (r) => r.failure_category,
  },
  { key: "message", header: "Failure message", width: "23%", render: (r) => <FailureMessage message={r.failure_message} /> },
];

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="truncate text-[14px] text-text">{children}</dd>
    </div>
  );
}

function RunHeader({ run }: { run: RunDetail }) {
  const total = run.total_test_count;
  const pct = (n: number) => (total > 0 ? formatPct((100 * n) / total) : EMPTY);
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="text-[18px] font-semibold leading-7 text-text">{run.scenario_name}</h2>
        <StatusPill status={run.status} />
        <span className="text-[13px] text-muted">ACCELQ run {run.accelq_run_id}</span>
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 md:grid-cols-4 xl:grid-cols-6">
        <Field label="Project">{run.project_name}</Field>
        <Field label="Job / Suite">{run.job_name ?? "Ad-hoc run"}</Field>
        <Field label="Environment">{humanize(run.environment)}</Field>
        <Field label="Browser / OS">
          {run.browser} · {run.os}
          {run.device ? ` · ${run.device}` : ""}
        </Field>
        <Field label="Build">{run.build_version ?? EMPTY}</Field>
        <Field label="Trigger">{run.trigger_source ? humanize(run.trigger_source) : EMPTY}</Field>
        <Field label="Started">{formatDateTime(run.started_at)}</Field>
        <Field label="Ended">{formatDateTime(run.ended_at)}</Field>
        <Field label="Duration">{formatDuration(run.duration_seconds)}</Field>
        <Field label="Queue time">{formatDuration(run.queue_seconds)}</Field>
        <Field label="Purpose">{run.purpose ?? EMPTY}</Field>
        <Field label="Tests">{formatCount(total)}</Field>
      </dl>
      <div className="mt-4 space-y-2">
        <StackedBar
          label={`Run results: ${run.pass_count} pass, ${run.fail_count} fail, ${run.not_run_count} not run, ${run.skipped_count} skipped`}
          segments={[
            { label: "Pass", value: run.pass_count, color: "var(--pass)" },
            { label: "Fail", value: run.fail_count, color: "var(--fail)" },
            { label: "Not run", value: run.not_run_count, color: "var(--neutral)" },
            { label: "Skipped", value: run.skipped_count, color: "var(--neutral-soft)" },
          ]}
        />
        <Legend
          align="left"
          items={[
            { label: "Pass", value: `${formatCount(run.pass_count)} · ${pct(run.pass_count)}`, color: "var(--pass)" },
            { label: "Fail", value: `${formatCount(run.fail_count)} · ${pct(run.fail_count)}`, color: "var(--fail)" },
            { label: "Not run", value: `${formatCount(run.not_run_count)} · ${pct(run.not_run_count)}`, color: "var(--neutral)" },
            { label: "Skipped", value: `${formatCount(run.skipped_count)} · ${pct(run.skipped_count)}`, color: "var(--neutral-soft)" },
          ]}
        />
      </div>
    </>
  );
}

export function RunDetailPage() {
  const { runId } = useParams();
  const { search } = useLocation();
  const { filters } = useFilters();
  const id = Number(runId);
  const query = useRun(Number.isInteger(id) && id > 0 ? id : 0, filters.tenant_id);
  useReportPageMeta([query.data?.meta]);

  const run = query.data?.data;
  const rows = useMemo(() => groupAttempts(run?.test_results ?? []), [run]);
  const notFound = query.error instanceof ApiError && query.error.status === 404;
  const headerState = notFound ? { status: "empty" as const, reason: `Run ${runId ?? ""} was not found.` } : cardState(query, false);
  const tableState = notFound
    ? headerState
    : cardState(query, rows.length === 0 && "This run has no test results (it may have been aborted before any test ran).");
  const retried = rows.filter((r) => r.attempts.length > 0).length;

  return (
    <div className="space-y-3">
      <Link
        to={{ pathname: "/executions", search }}
        className="inline-flex items-center gap-1.5 text-[14px] font-medium text-text hover:underline"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden />
        Back to Executions
      </Link>

      <Card>
        <StateBody
          state={headerState}
          skeleton={
            <div className="space-y-3">
              <Skeleton className="h-6 w-72" />
              <Skeleton className="h-16 w-full" />
              <Skeleton className="h-2.5 w-full" />
            </div>
          }
        >
          {() => run && <RunHeader run={run} />}
        </StateBody>
      </Card>

      <DataTable
        title="Test results"
        actions={
          run && (
            <span className="text-[12px] text-muted">
              {formatCount(rows.length)} tests · {formatCount(retried)} retried · earlier attempts are listed under their test
            </span>
          )
        }
        caption="Test results in this run, with retries grouped under their test"
        columns={COLUMNS}
        rows={rows}
        rowKey={(r) => r.test_result_id}
        subRows={(r) => r.attempts.map((a) => ({ ...a, attempts: [], passedOnRetry: false }))}
        state={tableState}
        defaultSort={{ key: "status", dir: "asc" }}
        skeletonRows={8}
      />
    </div>
  );
}
