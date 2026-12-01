/** TanStack Query hooks. Every dashboard query key includes the full normalised filters object,
 *  so any filter change refetches exactly the queries that depend on it. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { toApiQuery, type Filters } from "../filters/filters";
import { api, type Query, type Response } from "./client";
import type { AppSettingsUpdate, SavedViewIn } from "./types";

export type Granularity = "day" | "week";

const MINUTE = 60_000;

export function useMe() {
  return useQuery({
    queryKey: ["auth", "me"],
    queryFn: ({ signal }) => api.get("/auth/me", { signal }),
    retry: false,
    staleTime: 5 * MINUTE,
  });
}

export function useSnapshot(filters: Filters) {
  return useQuery({
    queryKey: ["snapshot", filters],
    queryFn: ({ signal }) => api.get("/api/snapshot", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useExecutionsTimeseries(filters: Filters, granularity: Granularity) {
  return useQuery({
    queryKey: ["executions", "timeseries", granularity, filters],
    queryFn: ({ signal }) =>
      api.get("/api/executions/timeseries", { query: { ...toApiQuery(filters), granularity }, signal }),
    placeholderData: keepPreviousData,
  });
}

export type BreakdownBy = NonNullable<Query<"/api/executions/breakdown">["by"]>;
export type RunsSort = NonNullable<Query<"/api/runs">["sort"]>;
export type RunsQuery = Pick<Query<"/api/runs">, "page" | "page_size" | "sort" | "test_case_id" | "test_status">;

export function useExecutionsSummary(filters: Filters) {
  return useQuery({
    queryKey: ["executions", "summary", filters],
    queryFn: ({ signal }) => api.get("/api/executions/summary", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useBreakdown(filters: Filters, by: BreakdownBy) {
  return useQuery({
    queryKey: ["executions", "breakdown", by, filters],
    queryFn: ({ signal }) => api.get("/api/executions/breakdown", { query: { ...toApiQuery(filters), by }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useTopFailingTests(filters: Filters, limit = 20) {
  return useQuery({
    queryKey: ["executions", "top-failing-tests", limit, filters],
    queryFn: ({ signal }) => api.get("/api/executions/top-failing-tests", { query: { ...toApiQuery(filters), limit }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useFailureCategories(filters: Filters) {
  return useQuery({
    queryKey: ["executions", "failure-categories", filters],
    queryFn: ({ signal }) => api.get("/api/executions/failure-categories", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useQueueStats(filters: Filters) {
  return useQuery({
    queryKey: ["executions", "queue", filters],
    queryFn: ({ signal }) => api.get("/api/executions/queue", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useRuns(filters: Filters, params: RunsQuery) {
  return useQuery({
    queryKey: ["runs", params, filters],
    queryFn: ({ signal }) => api.get("/api/runs", { query: { ...toApiQuery(filters), ...params }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useRun(runId: number, tenantId: number | null) {
  return useQuery({
    queryKey: ["run", runId, tenantId],
    queryFn: ({ signal }) =>
      api.get("/api/runs/{run_id}", { path: { run_id: runId }, query: tenantId === null ? {} : { tenant_id: tenantId }, signal }),
  });
}

export function useFilterOptions(tenantId: number | null) {
  return useQuery({
    queryKey: ["meta", "filters", tenantId],
    queryFn: ({ signal }) => api.get("/api/meta/filters", { query: tenantId === null ? {} : { tenant_id: tenantId }, signal }),
    staleTime: 10 * MINUTE,
  });
}

export function useSyncStatus() {
  return useQuery({
    queryKey: ["sync", "status"],
    queryFn: ({ signal }) => api.get("/sync/status", { signal }),
    refetchInterval: 5 * MINUTE,
  });
}

export function useSavedViews(tenantId: number | null) {
  return useQuery({
    queryKey: ["views", tenantId],
    queryFn: ({ signal }) => api.get("/api/views", { query: tenantId === null ? {} : { tenant_id: tenantId }, signal }),
  });
}

export function useCreateView(tenantId: number | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: SavedViewIn) =>
      api.post("/api/views", { query: tenantId === null ? {} : { tenant_id: tenantId }, body }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["views"] }),
  });
}

const tenantQuery = (tenantId: number | null) => (tenantId === null ? {} : { tenant_id: tenantId });

/** Page-level flakiness overrides; omitted keys fall back to the tenant's settings on the server. */
export type FlakinessOverrides = Pick<
  Query<"/api/flakiness/summary">,
  "min_runs" | "threshold_pct" | "last_n" | "outage_threshold_pct"
>;
export type FlakinessDimension = NonNullable<Query<"/api/flakiness/by-dimension">["by"]>;

export function useFlakinessSummary(filters: Filters, overrides: FlakinessOverrides) {
  return useQuery({
    queryKey: ["flakiness", "summary", overrides, filters],
    queryFn: ({ signal }) => api.get("/api/flakiness/summary", { query: { ...toApiQuery(filters), ...overrides }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useFlakyTests(filters: Filters, overrides: FlakinessOverrides, limit = 20) {
  return useQuery({
    queryKey: ["flakiness", "tests", limit, overrides, filters],
    queryFn: ({ signal }) =>
      api.get("/api/flakiness/tests", { query: { ...toApiQuery(filters), ...overrides, limit, only_flaky: true }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useFlakinessByDimension(filters: Filters, overrides: FlakinessOverrides, by: FlakinessDimension, tz: string) {
  return useQuery({
    queryKey: ["flakiness", "by-dimension", by, tz, overrides, filters],
    queryFn: ({ signal }) =>
      api.get("/api/flakiness/by-dimension", { query: { ...toApiQuery(filters), ...overrides, by, tz }, signal }),
    placeholderData: keepPreviousData,
  });
}

export type RegressionQuery = { pass_only: boolean };

export function useRegressionSummary(filters: Filters, q: RegressionQuery) {
  return useQuery({
    queryKey: ["regression", "summary", q, filters],
    queryFn: ({ signal }) => api.get("/api/regression/summary", { query: { ...toApiQuery(filters), ...q }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useRegressionTrend(filters: Filters, q: RegressionQuery) {
  return useQuery({
    queryKey: ["regression", "trend", q, filters],
    queryFn: ({ signal }) => api.get("/api/regression/trend", { query: { ...toApiQuery(filters), ...q }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useSlowestTests(filters: Filters, q: RegressionQuery, limit = 20) {
  return useQuery({
    queryKey: ["regression", "slowest-tests", limit, q, filters],
    queryFn: ({ signal }) =>
      api.get("/api/regression/slowest-tests", { query: { ...toApiQuery(filters), ...q, limit }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useRegressionParallelism(filters: Filters) {
  return useQuery({
    queryKey: ["regression", "parallelism", filters],
    queryFn: ({ signal }) => api.get("/api/regression/parallelism", { query: toApiQuery(filters), signal }),
  });
}

export function useAppSettings(tenantId: number | null) {
  return useQuery({
    queryKey: ["settings", tenantId],
    queryFn: ({ signal }) => api.get("/api/settings", { query: tenantQuery(tenantId), signal }),
  });
}

/** Settings feed every dashboard default, so a save refreshes everything. */
export function useUpdateSettings(tenantId: number | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AppSettingsUpdate) => api.put("/api/settings", { query: tenantQuery(tenantId), body }),
    onSuccess: (response) => {
      client.setQueryData(["settings", tenantId], response);
      void client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "settings" });
    },
  });
}

export function useSetJobRegression(tenantId: number | null) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ jobId, isRegression }: { jobId: number; isRegression: boolean }) =>
      api.put("/api/jobs/{job_id}/regression", {
        path: { job_id: jobId },
        query: tenantQuery(tenantId),
        body: { is_regression: isRegression },
      }),
    // Optimistic: the checkbox flips at once; a failure puts the server's state back.
    onMutate: async ({ jobId, isRegression }) => {
      const key = ["meta", "filters", tenantId];
      await client.cancelQueries({ queryKey: key });
      const before = client.getQueryData<FilterOptionsResponse>(key);
      if (before) {
        client.setQueryData<FilterOptionsResponse>(key, {
          ...before,
          data: { ...before.data, jobs: before.data.jobs.map((j) => (j.id === jobId ? { ...j, is_regression: isRegression } : j)) },
        });
      }
      return { before };
    },
    onError: (_error, _vars, context) => {
      if (context?.before) client.setQueryData(["meta", "filters", tenantId], context.before);
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: ["meta"] });
      void client.invalidateQueries({ queryKey: ["regression"] });
    },
  });
}

type FilterOptionsResponse = Response<"/api/meta/filters">;

// ------------------------------------------------------------------ users (Group 3)

export type ActivityFilter = "all" | "create" | "edit" | "execute";

export function useUsersSummary(filters: Filters, dormantDays: number) {
  return useQuery({
    queryKey: ["users", "summary", dormantDays, filters],
    queryFn: ({ signal }) =>
      api.get("/api/users/summary", { query: { ...toApiQuery(filters), dormant_days: dormantDays }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useActiveUsers(filters: Filters) {
  return useQuery({
    queryKey: ["users", "active", filters],
    queryFn: ({ signal }) => api.get("/api/users/active", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useUserHeatmap(filters: Filters, activity: ActivityFilter) {
  return useQuery({
    queryKey: ["users", "heatmap", activity, filters],
    queryFn: ({ signal }) =>
      api.get("/api/users/heatmap", {
        query: { ...toApiQuery(filters), ...(activity === "all" ? {} : { activity_type: [activity] }) },
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}

export function useLeaderboard(filters: Filters) {
  return useQuery({
    queryKey: ["users", "leaderboard", filters],
    queryFn: ({ signal }) => api.get("/api/users/leaderboard", { query: { ...toApiQuery(filters), limit: 200 }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useDormantUsers(filters: Filters, days: number, neverActiveOnly: boolean) {
  return useQuery({
    queryKey: ["users", "dormant", days, neverActiveOnly, filters],
    queryFn: ({ signal }) =>
      api.get("/api/users/dormant", {
        query: { ...toApiQuery(filters), days, never_active_only: neverActiveOnly },
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}

export function useUserDetail(userId: number, filters: Filters) {
  return useQuery({
    queryKey: ["users", "detail", userId, filters],
    queryFn: ({ signal }) =>
      api.get("/api/users/{user_id}", { path: { user_id: userId }, query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useUserActivity(userId: number, filters: Filters, granularity: Granularity) {
  return useQuery({
    queryKey: ["users", "activity", userId, granularity, filters],
    queryFn: ({ signal }) =>
      api.get("/api/users/{user_id}/activity", {
        path: { user_id: userId },
        query: { ...toApiQuery(filters), granularity },
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}

// ------------------------------------------------------------------ assets (Group 3)

export type AssetsMode = "cumulative" | "monthly";
export type StaleSort = NonNullable<Query<"/api/assets/stale">["sort"]>;

export function useAssetSummary(filters: Filters, staleDays: number | null) {
  return useQuery({
    queryKey: ["assets", "summary", staleDays, filters],
    queryFn: ({ signal }) =>
      api.get("/api/assets/summary", {
        query: { ...toApiQuery(filters), ...(staleDays === null ? {} : { stale_days: staleDays }) },
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}

export function useAssetTimeseries(filters: Filters, mode: AssetsMode, granularity: "week" | "month") {
  return useQuery({
    queryKey: ["assets", "timeseries", mode, granularity, filters],
    queryFn: ({ signal }) =>
      api.get("/api/assets/timeseries", { query: { ...toApiQuery(filters), mode, granularity }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useAssetsByCreator(filters: Filters) {
  return useQuery({
    queryKey: ["assets", "by-creator", filters],
    queryFn: ({ signal }) => api.get("/api/assets/by-creator", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useAssetVelocity(filters: Filters, sprintDays: number) {
  return useQuery({
    queryKey: ["assets", "velocity", sprintDays, filters],
    queryFn: ({ signal }) =>
      api.get("/api/assets/velocity", { query: { ...toApiQuery(filters), sprint_days: sprintDays }, signal }),
    placeholderData: keepPreviousData,
  });
}

export function useReuseRatio(filters: Filters) {
  return useQuery({
    queryKey: ["assets", "reuse", filters],
    queryFn: ({ signal }) => api.get("/api/assets/reuse-ratio", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export function useAssetMaintenance(filters: Filters) {
  return useQuery({
    queryKey: ["assets", "maintenance", filters],
    queryFn: ({ signal }) => api.get("/api/assets/maintenance", { query: toApiQuery(filters), signal }),
    placeholderData: keepPreviousData,
  });
}

export type StaleQuery = { days: number | null; page: number; pageSize: number; sort: StaleSort };

export function useStaleAssets(filters: Filters, q: StaleQuery) {
  return useQuery({
    queryKey: ["assets", "stale", q, filters],
    queryFn: ({ signal }) =>
      api.get("/api/assets/stale", {
        query: {
          ...toApiQuery(filters),
          ...(q.days === null ? {} : { days: q.days }),
          page: q.page,
          limit: q.pageSize,
          sort: q.sort,
        },
        signal,
      }),
    placeholderData: keepPreviousData,
  });
}
