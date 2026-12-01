/**
 * Executions page state that is not a global filter, kept in the URL next to the filters so every
 * view (breakdown dimension, runs page, sort, test drill-down) reloads and shares as-is.
 */
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { BreakdownBy, Granularity, RunsSort } from "../../api/queries";
import type { FilterOptions } from "../../api/types";
import type { Sort } from "../../components/DataTable";

export const BREAKDOWNS: readonly { key: BreakdownBy; label: string }[] = [
  { key: "project", label: "Project" },
  { key: "job", label: "Job / Suite" },
  { key: "environment", label: "Environment" },
  { key: "browser", label: "Browser" },
  { key: "os", label: "OS" },
  { key: "trigger", label: "Trigger" },
];

/** Server sort keys the runs table exposes (each also as "-key" for descending). */
export const RUN_SORT_KEYS = [
  "started_at",
  "project",
  "job",
  "scenario",
  "environment",
  "platform",
  "duration_seconds",
  "fail_count",
  "status",
] as const satisfies readonly RunsSort[];

export const DEFAULT_RUN_SORT: RunsSort = "-started_at";
export const RUNS_PAGE_SIZE = 50;

export type ExecutionsParams = {
  granularity: Granularity | null;
  breakdown: BreakdownBy;
  page: number;
  sort: RunsSort;
  testCaseId: number | null;
  /** Only "fail" is offered by the UI (top failing tests). */
  testStatus: "fail" | null;
};

const PARAM = {
  granularity: "granularity",
  breakdown: "breakdown",
  page: "runs_page",
  sort: "runs_sort",
  testCaseId: "test_case_id",
  testStatus: "test_status",
} as const satisfies Record<keyof ExecutionsParams, string>;

const SORT_SET = new Set<string>(RUN_SORT_KEYS.flatMap((k) => [k, `-${k}`]));
const BREAKDOWN_SET = new Set<string>(BREAKDOWNS.map((b) => b.key));

export function parseExecutionsParams(search: URLSearchParams): ExecutionsParams {
  const granularity = search.get(PARAM.granularity);
  const breakdown = search.get(PARAM.breakdown) ?? "project";
  const page = Number(search.get(PARAM.page) ?? "1");
  const sort = search.get(PARAM.sort) ?? DEFAULT_RUN_SORT;
  const testCaseId = Number(search.get(PARAM.testCaseId));
  const hasTest = Number.isInteger(testCaseId) && testCaseId > 0;
  return {
    granularity: granularity === "day" || granularity === "week" ? granularity : null,
    breakdown: BREAKDOWN_SET.has(breakdown) ? (breakdown as BreakdownBy) : "project",
    page: Number.isInteger(page) && page > 0 ? page : 1,
    sort: SORT_SET.has(sort) ? (sort as RunsSort) : DEFAULT_RUN_SORT,
    testCaseId: hasTest ? testCaseId : null,
    testStatus: hasTest && search.get(PARAM.testStatus) === "fail" ? "fail" : null,
  };
}

/** Write params into a copy of `base`, dropping defaults so URLs stay short. */
export function writeExecutionsParams(p: ExecutionsParams, base: URLSearchParams): URLSearchParams {
  const out = new URLSearchParams(base);
  for (const key of Object.values(PARAM)) out.delete(key);
  if (p.granularity) out.set(PARAM.granularity, p.granularity);
  if (p.breakdown !== "project") out.set(PARAM.breakdown, p.breakdown);
  if (p.page > 1) out.set(PARAM.page, String(p.page));
  if (p.sort !== DEFAULT_RUN_SORT) out.set(PARAM.sort, p.sort);
  if (p.testCaseId !== null) {
    out.set(PARAM.testCaseId, String(p.testCaseId));
    if (p.testStatus) out.set(PARAM.testStatus, p.testStatus);
  }
  return out;
}

export function useExecutionsParams(): [ExecutionsParams, (patch: Partial<ExecutionsParams>) => void] {
  const [search, setSearch] = useSearchParams();
  const key = search.toString();
  const params = useMemo(() => parseExecutionsParams(new URLSearchParams(key)), [key]);
  const update = useCallback(
    (patch: Partial<ExecutionsParams>) => {
      setSearch((current) => writeExecutionsParams({ ...parseExecutionsParams(current), ...patch }, current));
    },
    [setSearch],
  );
  return [params, update];
}

export function sortToTable(sort: RunsSort): Sort {
  return sort.startsWith("-") ? { key: sort.slice(1), dir: "desc" } : { key: sort, dir: "asc" };
}

export function sortFromTable(sort: Sort): RunsSort {
  const value = sort.dir === "desc" ? `-${sort.key}` : sort.key;
  return SORT_SET.has(value) ? (value as RunsSort) : DEFAULT_RUN_SORT;
}

/** A dimension can be broken down only if ACCELQ gave us at least one real value for it. */
export function availableBreakdowns(options: FilterOptions | undefined): Record<BreakdownBy, boolean> {
  const real = (values: readonly string[] | undefined) => (values ?? []).some((v) => v !== "unknown");
  return {
    project: (options?.projects.length ?? 0) > 0,
    job: (options?.jobs.length ?? 0) > 0,
    environment: real(options?.environments),
    browser: real(options?.browsers),
    os: real(options?.os),
    trigger: (options?.trigger_sources.length ?? 0) > 0,
  };
}
