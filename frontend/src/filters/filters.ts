/**
 * Global dashboard filters. The URL query string is the single source of truth and uses the
 * API's own parameter names, so a page URL maps 1:1 onto API queries (and can be shared).
 */
import type { Query } from "../api/client";
import type { ViewFilters } from "../api/types";

/** The common filter params every dashboard endpoint accepts (generated from the contract). */
export type FilterQuery = Query<"/api/executions/summary">;
export type RangeKey = NonNullable<FilterQuery["range"]>;
export type FilterParam = keyof FilterQuery;
export type DimensionKey = "project_ids" | "job_ids" | "environments" | "browsers" | "os";

export type Filters = {
  tenant_id: number | null;
  range: RangeKey;
  from: string | null;
  to: string | null;
  compare: boolean;
  project_ids: number[];
  job_ids: number[];
  environments: string[];
  browsers: string[];
  os: string[];
};

export const DEFAULT_RANGE: RangeKey = "30d";
export const RANGES: readonly { key: RangeKey; label: string }[] = [
  { key: "7d", label: "7d" },
  { key: "30d", label: "30d" },
  { key: "90d", label: "90d" },
  { key: "quarter", label: "Quarter" },
  { key: "custom", label: "Custom" },
];
const RANGE_KEYS = new Set<string>(RANGES.map((r) => r.key));
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const FILTER_KEYS = [
  "tenant_id",
  "range",
  "from",
  "to",
  "compare",
  "project_ids",
  "job_ids",
  "environments",
  "browsers",
  "os",
] as const satisfies readonly FilterParam[];

const uniqueSorted = <T extends string | number>(values: T[]): T[] =>
  [...new Set(values)].sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));

const ints = (values: string[]): number[] =>
  uniqueSorted(values.map(Number).filter((n) => Number.isInteger(n) && n > 0));

const strings = (values: string[]): string[] => uniqueSorted(values.map((v) => v.trim()).filter(Boolean));

/** Parse the URL. Anything invalid falls back to the default instead of producing a 422. */
export function parseFilters(search: URLSearchParams): Filters {
  const rawRange = search.get("range") ?? DEFAULT_RANGE;
  let range: RangeKey = RANGE_KEYS.has(rawRange) ? (rawRange as RangeKey) : DEFAULT_RANGE;
  let from = search.get("from");
  let to = search.get("to");
  if (range === "custom") {
    const valid = from !== null && to !== null && ISO_DATE.test(from) && ISO_DATE.test(to) && from <= to;
    if (!valid) range = DEFAULT_RANGE;
  }
  if (range !== "custom") {
    from = null;
    to = null;
  }
  const tenant = Number(search.get("tenant_id"));
  return {
    tenant_id: Number.isInteger(tenant) && tenant > 0 ? tenant : null,
    range,
    from,
    to,
    compare: search.get("compare") === "true",
    project_ids: ints(search.getAll("project_ids")),
    job_ids: ints(search.getAll("job_ids")),
    environments: strings(search.getAll("environments")),
    browsers: strings(search.getAll("browsers")),
    os: strings(search.getAll("os")),
  };
}

/** The API query for these filters: empty lists and defaults dropped. */
export function toApiQuery(f: Filters): FilterQuery {
  const q: FilterQuery = { range: f.range };
  if (f.tenant_id !== null) q.tenant_id = f.tenant_id;
  if (f.range === "custom" && f.from && f.to) {
    q.from = f.from;
    q.to = f.to;
  }
  if (f.compare) q.compare = true;
  if (f.project_ids.length) q.project_ids = f.project_ids;
  if (f.job_ids.length) q.job_ids = f.job_ids;
  if (f.environments.length) q.environments = f.environments;
  if (f.browsers.length) q.browsers = f.browsers;
  if (f.os.length) q.os = f.os;
  return q;
}

/** Write filters into a copy of `base` (keeping page-specific params), omitting the default range. */
export function writeFilters(filters: Filters, base = new URLSearchParams()): URLSearchParams {
  const out = new URLSearchParams(base);
  for (const key of FILTER_KEYS) out.delete(key);
  for (const [key, value] of Object.entries(toApiQuery(filters))) {
    if (key === "range" && value === DEFAULT_RANGE) continue;
    const items: unknown[] = Array.isArray(value) ? value : [value];
    for (const item of items) out.append(key, String(item));
  }
  return out;
}

/** Only the filter part of a query string, normalised (used to carry filters across pages). */
export function filterSearch(search: URLSearchParams): string {
  const s = writeFilters(parseFilters(search)).toString();
  return s ? `?${s}` : "";
}

export function activeDimensionCount(f: Filters): number {
  return f.project_ids.length + f.job_ids.length + f.environments.length + f.browsers.length + f.os.length;
}

/** Days covered by the selected range (inclusive); picks the chart granularity. */
export function rangeDays(f: Filters): number {
  if (f.range === "custom" && f.from && f.to) {
    return Math.round((Date.parse(f.to) - Date.parse(f.from)) / 86_400_000) + 1;
  }
  return { "7d": 7, "30d": 30, "90d": 90, quarter: 92, custom: 30 }[f.range];
}

/**
 * Saved views store filters under the API's own param names (the backend rejects anything else),
 * so loading one is: drop empty values, write the rest to the URL. Values the parser rejects
 * (e.g. a custom range without dates) fall back to defaults like any hand-edited URL.
 */
export function filtersFromView(saved: ViewFilters): URLSearchParams {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(saved)) {
    if (value === null) continue;
    const items: unknown[] = Array.isArray(value) ? value : [value];
    for (const item of items) search.append(key, String(item));
  }
  return writeFilters(parseFilters(search));
}
