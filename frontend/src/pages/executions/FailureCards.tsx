import { useMemo } from "react";

import { useFailureCategories, useQueueStats, useTopFailingTests } from "../../api/queries";
import type { FailingTest } from "../../api/types";
import { BarList } from "../../components/BarList";
import { Card, StateBody } from "../../components/Card";
import { DataTable, type Column } from "../../components/DataTable";
import { Skeleton } from "../../components/Skeleton";
import type { Filters } from "../../filters/filters";
import { cardState } from "../../lib/cardState";
import { formatCount, formatDateTime, formatDuration, formatPct, humanize } from "../../lib/format";

const UNCATEGORISED = "uncategorized"; // the API's key for failures without a category

export function TopFailingTestsCard({ filters, onOpen }: { filters: Filters; onOpen: (test: FailingTest) => void }) {
  const query = useTopFailingTests(filters, 20);
  const tests = query.data?.data ?? [];
  const state = cardState(query, tests.length === 0 && "No failing tests in this period.");
  const columns = useMemo<Column<FailingTest>[]>(
    () => [
      {
        key: "name",
        header: "Test",
        width: "40%",
        render: (t) => (
          <span className="block max-w-[300px] truncate font-medium" title={t.name}>
            {t.name}
          </span>
        ),
        sortValue: (t) => t.name,
      },
      {
        key: "project",
        header: "Project",
        width: "18%",
        render: (t) => <span className="whitespace-nowrap">{t.project_name}</span>,
        sortValue: (t) => t.project_name,
      },
      {
        key: "failures",
        header: "Failures",
        align: "right",
        width: "11%",
        render: (t) => formatCount(t.failures),
        sortValue: (t) => t.failures,
      },
      {
        key: "rate",
        header: "Fail rate",
        align: "right",
        width: "11%",
        render: (t) => formatPct(t.failure_rate),
        sortValue: (t) => t.failure_rate,
      },
      {
        key: "last",
        header: "Last failed",
        width: "20%",
        render: (t) => <span className="whitespace-nowrap">{formatDateTime(t.last_failed_at)}</span>,
        sortValue: (t) => t.last_failed_at,
      },
    ],
    [],
  );
  return (
    <DataTable
      title="Top failing tests"
      actions={<span className="text-[12px] text-muted">Final attempt per run · click to see the runs</span>}
      caption="Top 20 failing tests in the period"
      columns={columns}
      rows={tests}
      rowKey={(t) => t.test_case_id}
      state={state}
      defaultSort={{ key: "failures", dir: "desc" }}
      onRowClick={onOpen}
      rowLabel={(t) => `${t.name}: show runs where it failed`}
      skeletonRows={8}
      dense
    />
  );
}

export function FailureCategoriesCard({ filters }: { filters: Filters }) {
  const query = useFailureCategories(filters);
  const categories = query.data?.data ?? [];
  const state = cardState(query, categories.length === 0 && "No failures in this period.");
  return (
    <Card>
      <header className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">Failure categories</h2>
        <span className="text-[12px] text-muted">Failed tests, final attempt</span>
      </header>
      <StateBody
        state={state}
        skeleton={
          <div className="space-y-3 py-1">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-4 w-full" />
            ))}
          </div>
        }
      >
        {() => (
          <BarList
            label="Failures by category"
            compact
            valueHeaders={["Failures", "Share"]}
            rows={categories.map((c) => {
              const uncategorised = c.category === UNCATEGORISED;
              const name = uncategorised ? "Uncategorised" : humanize(c.category.replace(/_/g, " "));
              return {
                key: c.category,
                label: name,
                segments: [{ label: name, value: c.failures, color: uncategorised ? "var(--neutral)" : "var(--fail)" }],
                values: [formatCount(c.failures), formatPct(c.share_pct)],
              };
            })}
          />
        )}
      </StateBody>
    </Card>
  );
}

function Stat({ label, value, testId }: { label: string; value: string; testId?: string }) {
  return (
    <div>
      <p className="text-[13px] text-muted">{label}</p>
      <p data-testid={testId} className="text-[22px] font-semibold leading-8 text-text">
        {value}
      </p>
    </div>
  );
}

export function QueueCard({ filters }: { filters: Filters }) {
  const query = useQueueStats(filters);
  const q = query.data?.data;
  const state = cardState(query, q?.runs_with_queue_data === 0 && "No runs with queue timestamps in this period.");
  const parallelism = q?.parallelism;
  return (
    <Card>
      <header className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">Queue &amp; wait time</h2>
        {q && <span className="text-[12px] text-muted">{formatCount(q.runs_with_queue_data)} runs with queue timestamps</span>}
      </header>
      <StateBody
        state={state}
        compact
        skeleton={
          <div className="flex gap-10 py-1">
            <Skeleton className="h-10 w-28" />
            <Skeleton className="h-10 w-28" />
          </div>
        }
      >
        {() =>
          q && (
            <div className="flex flex-wrap items-end gap-x-12 gap-y-3">
              <Stat label="Avg queue time" value={formatDuration(q.avg_queue_seconds)} testId="queue-avg" />
              <Stat label="p90 queue time" value={formatDuration(q.p90_queue_seconds)} testId="queue-p90" />
              {parallelism?.available ? (
                <>
                  <Stat label="Peak concurrent runs" value={formatCount(parallelism.peak_concurrent_runs)} />
                  <Stat
                    label="Avg concurrent runs"
                    value={parallelism.avg_concurrent_runs === null ? "—" : parallelism.avg_concurrent_runs.toFixed(1)}
                  />
                </>
              ) : (
                <p className="pb-1 text-[13px] text-muted">
                  Parallelism not available{parallelism ? `: ${parallelism.reason}` : ""}.
                </p>
              )}
            </div>
          )
        }
      </StateBody>
    </Card>
  );
}
