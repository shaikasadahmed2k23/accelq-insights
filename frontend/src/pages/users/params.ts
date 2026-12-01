/** User Activity page state in the URL: heatmap activity type and the dormant-list controls. */
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { ActivityFilter } from "../../api/queries";

export const ACTIVITY_FILTERS: readonly { key: ActivityFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "create", label: "Create" },
  { key: "edit", label: "Edit" },
  { key: "execute", label: "Execute" },
];

export const DEFAULT_DORMANT_DAYS = 30;

export type UsersParams = { activity: ActivityFilter; dormantDays: number; neverActive: boolean };

const P = { activity: "activity", dormantDays: "dormant_days", neverActive: "never_active" } as const;
const ACTIVITY_SET = new Set<string>(ACTIVITY_FILTERS.map((a) => a.key));

export function parseUsersParams(search: URLSearchParams): UsersParams {
  const activity = search.get(P.activity) ?? "all";
  const days = Number(search.get(P.dormantDays));
  return {
    activity: ACTIVITY_SET.has(activity) ? (activity as ActivityFilter) : "all",
    dormantDays: Number.isInteger(days) && days >= 1 && days <= 3650 ? days : DEFAULT_DORMANT_DAYS,
    neverActive: search.get(P.neverActive) === "true",
  };
}

export function useUsersParams(): [UsersParams, (patch: Partial<UsersParams>) => void] {
  const [search, setSearch] = useSearchParams();
  const key = search.toString();
  const params = useMemo(() => parseUsersParams(new URLSearchParams(key)), [key]);
  const update = useCallback(
    (patch: Partial<UsersParams>) =>
      setSearch((current) => {
        const next = { ...parseUsersParams(current), ...patch };
        const out = new URLSearchParams(current);
        if (next.activity === "all") out.delete(P.activity);
        else out.set(P.activity, next.activity);
        if (next.dormantDays === DEFAULT_DORMANT_DAYS) out.delete(P.dormantDays);
        else out.set(P.dormantDays, String(next.dormantDays));
        if (next.neverActive) out.set(P.neverActive, "true");
        else out.delete(P.neverActive);
        return out;
      }),
    [setSearch],
  );
  return [params, update];
}
