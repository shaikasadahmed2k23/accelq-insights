/** Number and date formatting. One locale so the UI reads consistently: 1,248 · 1.92M · 94.2%. */
import { format } from "date-fns";

const LOCALE = "en-US";
const integer = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 2 });
const axis = new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 1 });
const percent = new Intl.NumberFormat(LOCALE, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const bucketDay = new Intl.DateTimeFormat(LOCALE, { month: "short", day: "2-digit", timeZone: "UTC" });
const bucketDayYear = new Intl.DateTimeFormat(LOCALE, { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

export const EMPTY = "—";

/** 1,248 below a million, 1.92M above. */
export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return EMPTY;
  return Math.abs(n) >= 1_000_000 ? compact.format(n) : integer.format(n);
}

/** Exact integer, always with separators (tooltips). */
export function formatExact(n: number | null | undefined): string {
  return n === null || n === undefined ? EMPTY : integer.format(n);
}

/** Axis ticks: 0, 10K, 1.5M. */
export function formatAxis(n: number): string {
  return axis.format(n);
}

/** Percent with one decimal: 94.2%. Input is already a percentage (0-100). */
export function formatPct(n: number | null | undefined): string {
  return n === null || n === undefined ? EMPTY : `${percent.format(n)}%`;
}

/** "Nov 29, 2026 20:47" in the browser's local time. */
export function formatDateTime(iso: string | null | undefined): string {
  return iso ? format(new Date(iso), "MMM d, yyyy HH:mm") : EMPTY;
}

/** "13:00" in the browser's local time. */
export function formatClock(iso: string): string {
  return format(new Date(iso), "HH:mm");
}

/** Report buckets are UTC days, so label them in UTC (a local offset would shift the day). */
export function formatBucket(iso: string): string {
  return bucketDay.format(new Date(iso));
}

/** "Nov 24 – Nov 30, 2026" for a half-open bucket [start, end). */
export function formatBucketRange(startIso: string, endIso: string): string {
  const start = new Date(startIso);
  const lastDay = new Date(new Date(endIso).getTime() - 86_400_000);
  if (lastDay.getTime() <= start.getTime()) return bucketDayYear.format(start);
  return `${bucketDay.format(start)} – ${bucketDayYear.format(lastDay)}`;
}

/** "Nov 1 – Nov 30, 2026" for inclusive ISO dates (yyyy-mm-dd); one day is "Nov 30, 2026". */
export function formatDateSpan(from: string, to: string): string {
  const a = new Date(`${from}T00:00:00Z`);
  const b = new Date(`${to}T00:00:00Z`);
  if (from === to) return bucketDayYear.format(a);
  return `${bucketDay.format(a)} – ${bucketDayYear.format(b)}`;
}

/** "just now", "12 min ago", "3 h ago", "2 d ago". */
export function formatRelative(iso: string, now: number): string {
  const minutes = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.floor(hours / 24)} d ago`;
}

/** Short display label for raw dimension values: "qa" -> "QA", "staging" -> "Staging". */
export function humanize(value: string): string {
  if (value.length <= 3) return value.toUpperCase();
  return value.charAt(0).toUpperCase() + value.slice(1);
}

/** "38s", "4m 12s", "1h 05m". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return EMPTY;
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const minutes = Math.floor(s / 60);
  if (minutes < 60) return `${minutes}m ${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

/** Signed count with a real minus sign: "+12", "−27", "0". */
export function formatSigned(n: number): string {
  if (n === 0) return "0";
  return `${n > 0 ? "+" : "−"}${formatExact(Math.abs(n))}`;
}

/** Signed percentage points with one decimal: "+0.3 pts", "−1.2 pts". */
export function formatPts(n: number): string {
  const abs = percent.format(Math.abs(n));
  if (abs === "0.0") return "0.0 pts";
  return `${n > 0 ? "+" : "−"}${abs} pts`;
}

/** Axis ticks for durations: "0m", "45m", "1h", "1h 30m". */
export function formatAxisDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const rest = minutes % 60;
  return rest ? `${Math.floor(minutes / 60)}h ${rest}m` : `${minutes / 60}h`;
}

/** "previous 30d" from the comparison period the API used (ISO start/end, end exclusive). */
export function previousLabel(period: { start: string; end: string }): string {
  const days = Math.round((Date.parse(period.end) - Date.parse(period.start)) / 86_400_000);
  return `previous ${days}d`;
}

/** "today", "yesterday", "3 days ago" (calendar days in local time). */
export function formatDaysAgo(iso: string, now: number): string {
  const startOf = (t: number) => new Date(new Date(t).toDateString()).getTime();
  const days = Math.round((startOf(now) - startOf(new Date(iso).getTime())) / 86_400_000);
  if (days <= 0) return "today";
  if (days === 1) return "yesterday";
  return `${days} days ago`;
}

/** "Nov 30, 2026" for a calendar date (yyyy-mm-dd), no time zone shift. */
export function formatDay(isoDate: string): string {
  return bucketDayYear.format(new Date(`${isoDate}T00:00:00Z`));
}

const monthLabel = new Intl.DateTimeFormat(LOCALE, { month: "short", year: "numeric", timeZone: "UTC" });

/** "Nov 2026" for a UTC month bucket. */
export function formatMonth(iso: string): string {
  return monthLabel.format(new Date(iso));
}

export const PARTIAL_IN_PROGRESS = "Partial — period still in progress";

/** Tooltip note for a partial bucket: still running, or cut short by the selected range. */
export function partialReason(bucketEndIso: string, now: number = Date.now()): string {
  return Date.parse(bucketEndIso) > now ? PARTIAL_IN_PROGRESS : "Partial — only the days inside the selected range";
}
