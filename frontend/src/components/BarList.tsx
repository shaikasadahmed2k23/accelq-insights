import type { ReactNode } from "react";

import { StackedBar, type StackedSegment } from "./StackedBar";

export type BarListRow = {
  key: string;
  label: string;
  segments: StackedSegment[];
  /** Right-hand columns (counts, rates), aligned across rows. */
  values: ReactNode[];
  /** Makes the row clickable (drill-down). */
  onClick?: () => void;
  actionLabel?: string;
  selected?: boolean;
};

type BarListProps = {
  rows: readonly BarListRow[];
  /** Headers for the right-hand value columns. */
  valueHeaders: string[];
  /** Bars are scaled to the largest row total (true) or each fills 100% (false). */
  scaled?: boolean;
  label: string;
  /** Narrower label and value columns, for half-width cards. */
  compact?: boolean;
};

/** Horizontal bars, one per row: label, bar, then aligned numbers. */
export function BarList({ rows, valueHeaders, scaled = true, label, compact = false }: BarListProps) {
  const max = Math.max(1, ...rows.map((r) => r.segments.reduce((sum, s) => sum + s.value, 0)));
  const labelCol = compact ? "minmax(88px,128px)" : "minmax(96px,180px)";
  const grid = `${labelCol} minmax(0,1fr) ${valueHeaders.map(() => "auto").join(" ")}`;
  const valueWidth = compact ? "min-w-[52px]" : "min-w-[64px]";
  const gap = compact ? "gap-x-3" : "gap-x-4";
  return (
    <div role="table" aria-label={label} className="text-[13px]">
      <div role="row" className={`grid items-center ${gap} px-2 pb-1.5 text-2xs font-semibold uppercase tracking-wide text-muted`} style={{ gridTemplateColumns: grid }}>
        <span role="columnheader">Value</span>
        <span role="columnheader" className="sr-only">
          Distribution
        </span>
        {valueHeaders.map((h) => (
          <span key={h} role="columnheader" className={`${valueWidth} text-right`}>
            {h}
          </span>
        ))}
      </div>
      <div role="rowgroup">
        {rows.map((row) => {
          const total = row.segments.reduce((sum, s) => sum + s.value, 0);
          return (
            <div
              key={row.key}
              role="row"
              data-selected={row.selected || undefined}
              className={`relative grid w-full items-center ${gap} rounded px-2 py-1.5 ${row.selected ? "bg-subtle" : ""} ${
                row.onClick ? "hover:bg-subtle has-[:focus-visible]:bg-subtle" : ""
              }`}
              style={{ gridTemplateColumns: grid }}
            >
              <span role="cell" className="truncate font-medium text-text" title={row.label}>
                {row.onClick ? (
                  // The button covers the whole row (after:inset-0), so any part of it is clickable.
                  <button type="button" onClick={row.onClick} aria-label={row.actionLabel} className="text-left after:absolute after:inset-0 focus-visible:outline-none">
                    {row.label}
                  </button>
                ) : (
                  row.label
                )}
              </span>
              <span role="cell" className="block">
                <span className="block" style={{ width: scaled ? `${Math.max(2, (100 * total) / max)}%` : "100%" }}>
                  <StackedBar segments={row.segments} label={`${row.label}: ${row.segments.map((s) => `${s.label} ${s.value}`).join(", ")}`} />
                </span>
              </span>
              {row.values.map((v, i) => (
                <span key={i} role="cell" className={`${valueWidth} text-right text-text`}>
                  {v}
                </span>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
