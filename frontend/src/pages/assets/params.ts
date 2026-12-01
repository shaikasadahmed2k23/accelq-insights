/** Asset Building page state in the URL: chart mode, sprint length and the stale-assets table. */
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { AssetsMode, StaleSort } from "../../api/queries";
import type { Sort } from "../../components/DataTable";

export const MODES: readonly { key: AssetsMode; label: string }[] = [
  { key: "cumulative", label: "Cumulative" },
  { key: "monthly", label: "Per month" },
];

export const DEFAULT_SPRINT_DAYS = 14;
export const STALE_PAGE_SIZE = 25;
export const DEFAULT_STALE_SORT: StaleSort = "last_executed";
const STALE_SORTS = new Set<string>(
  ["last_executed", "name", "type", "project", "created_by"].flatMap((k) => [k, `-${k}`]),
);

export type AssetsParams = {
  mode: AssetsMode;
  sprintDays: number;
  /** null = the tenant's Settings value. */
  staleDays: number | null;
  stalePage: number;
  staleSort: StaleSort;
};

const P = { mode: "assets_mode", sprintDays: "sprint_days", staleDays: "stale_days", stalePage: "stale_page", staleSort: "stale_sort" } as const;

const intIn = (raw: string | null, min: number, max: number): number | null => {
  const n = Number(raw);
  return raw !== null && Number.isInteger(n) && n >= min && n <= max ? n : null;
};

export function parseAssetsParams(search: URLSearchParams): AssetsParams {
  const sort = search.get(P.staleSort) ?? DEFAULT_STALE_SORT;
  return {
    mode: search.get(P.mode) === "monthly" ? "monthly" : "cumulative",
    sprintDays: intIn(search.get(P.sprintDays), 1, 90) ?? DEFAULT_SPRINT_DAYS,
    staleDays: intIn(search.get(P.staleDays), 1, 3650),
    stalePage: intIn(search.get(P.stalePage), 1, 100_000) ?? 1,
    staleSort: STALE_SORTS.has(sort) ? (sort as StaleSort) : DEFAULT_STALE_SORT,
  };
}

export function useAssetsParams(): [AssetsParams, (patch: Partial<AssetsParams>) => void] {
  const [search, setSearch] = useSearchParams();
  const key = search.toString();
  const params = useMemo(() => parseAssetsParams(new URLSearchParams(key)), [key]);
  const update = useCallback(
    (patch: Partial<AssetsParams>) =>
      setSearch((current) => {
        const next = { ...parseAssetsParams(current), ...patch };
        const out = new URLSearchParams(current);
        const put = (k: string, v: string | null) => (v === null ? out.delete(k) : out.set(k, v));
        put(P.mode, next.mode === "cumulative" ? null : next.mode);
        put(P.sprintDays, next.sprintDays === DEFAULT_SPRINT_DAYS ? null : String(next.sprintDays));
        put(P.staleDays, next.staleDays === null ? null : String(next.staleDays));
        put(P.stalePage, next.stalePage === 1 ? null : String(next.stalePage));
        put(P.staleSort, next.staleSort === DEFAULT_STALE_SORT ? null : next.staleSort);
        return out;
      }),
    [setSearch],
  );
  return [params, update];
}

export function staleSortToTable(sort: StaleSort): Sort {
  return sort.startsWith("-") ? { key: sort.slice(1), dir: "desc" } : { key: sort, dir: "asc" };
}

export function staleSortFromTable(sort: Sort): StaleSort {
  const value = sort.dir === "desc" ? `-${sort.key}` : sort.key;
  return STALE_SORTS.has(value) ? (value as StaleSort) : DEFAULT_STALE_SORT;
}
