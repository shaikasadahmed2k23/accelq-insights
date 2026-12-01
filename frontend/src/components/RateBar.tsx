import { formatPct } from "../lib/format";

type RateBarProps = {
  /** Percentage 0-100 (null shows a dash and an empty track). */
  value: number | null;
  /** Bar colour, a CSS colour or token var. */
  color?: string;
  /** Track width in px. */
  width?: number;
  /** Number shown next to the bar; defaults to the percentage. */
  label?: string;
  /** Value that fills the track (default 100); pass the column's largest value to compare rows. */
  max?: number;
};

/** A number with a slim bar after it, for rates inside table cells. */
export function RateBar({ value, color = "var(--text)", width = 72, label, max = 100 }: RateBarProps) {
  const pct = value === null || max <= 0 ? 0 : Math.min(100, Math.max(0, (100 * value) / max));
  return (
    <span className="inline-flex items-center justify-end gap-2 whitespace-nowrap">
      <span className="tabular-nums">{label ?? formatPct(value)}</span>
      <span aria-hidden className="block h-1.5 shrink-0 overflow-hidden rounded-full bg-subtle" style={{ width }}>
        <span className="block h-full rounded-full" style={{ width: `${pct}%`, background: color }} />
      </span>
    </span>
  );
}
