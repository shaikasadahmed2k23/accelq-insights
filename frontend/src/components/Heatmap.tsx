import { useState, type FocusEvent, type MouseEvent, type ReactNode } from "react";

import { formatExact } from "../lib/format";

export type HeatAxisItem = { id: number; label: string };

type HeatmapProps = {
  rows: readonly HeatAxisItem[];
  columns: readonly HeatAxisItem[];
  /** Count for a cell; 0 / missing = empty cell. */
  value: (rowId: number, columnId: number) => number;
  /** Accessible name of the grid. */
  label: string;
  rowHeader: string;
  /** Tooltip lines for a cell. */
  tooltip: (row: HeatAxisItem, column: HeatAxisItem, count: number) => ReactNode;
  onCellClick?: (row: HeatAxisItem, column: HeatAxisItem) => void;
  cellActionLabel?: (row: HeatAxisItem, column: HeatAxisItem, count: number) => string;
};

const STEPS = 5;
const STEP_COLOR = ["var(--heat-1)", "var(--heat-2)", "var(--heat-3)", "var(--heat-4)", "var(--heat-5)"];

/** Equal-width bins from 1 to max; bin i (0-based) covers (i*step, (i+1)*step]. */
function heatBins(max: number): { step: number; ranges: { from: number; to: number; color: string }[] } {
  const step = Math.max(1, Math.ceil(max / STEPS));
  const ranges = [];
  for (let i = 0; i < STEPS; i++) {
    const from = i * step + 1;
    if (from > Math.max(max, 1)) break;
    ranges.push({ from, to: Math.min((i + 1) * step, Math.max(max, 1)), color: STEP_COLOR[i] ?? "var(--heat-5)" });
  }
  return { step, ranges };
}

type Hover = { row: HeatAxisItem; column: HeatAxisItem; count: number; x: number; y: number };

/**
 * Counts on a single-hue sequential scale (--surface to --accent, 5 steps) with a range legend.
 * Empty cells stay white with a thin border. The tooltip is position: fixed so scroll containers
 * can't clip it.
 */
export function Heatmap({ rows, columns, value, label, rowHeader, tooltip, onCellClick, cellActionLabel }: HeatmapProps) {
  const [hover, setHover] = useState<Hover | null>(null);
  let max = 0;
  for (const r of rows) for (const c of columns) max = Math.max(max, value(r.id, c.id));
  const { step, ranges } = heatBins(max);
  const colorOf = (n: number) => STEP_COLOR[Math.min(STEPS, Math.ceil(n / step)) - 1] ?? "var(--heat-5)";

  const show = (row: HeatAxisItem, column: HeatAxisItem, count: number, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setHover({ row, column, count, x: r.left + r.width / 2, y: r.bottom });
  };

  return (
    <div>
      <div className="overflow-x-auto" onMouseLeave={() => setHover(null)}>
        <table aria-label={label} className="w-full border-separate border-spacing-[3px] text-[13px]">
          <thead>
            <tr>
              <th scope="col" className="pb-1 pr-2 text-left text-2xs font-semibold uppercase tracking-wide text-muted">
                {rowHeader}
              </th>
              {columns.map((c) => (
                <th key={c.id} scope="col" className="whitespace-nowrap px-1 pb-1 text-center text-[12px] font-semibold text-text">
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <th scope="row" className="whitespace-nowrap pr-2 text-left font-medium text-text">
                  {r.label}
                </th>
                {columns.map((c) => {
                  const n = value(r.id, c.id);
                  const dark = n > 0 && Math.ceil(n / step) >= 4;
                  const style = n > 0 ? { background: colorOf(n) } : undefined;
                  const common = {
                    "data-count": n,
                    "data-row": r.id,
                    "data-col": c.id,
                    onMouseEnter: (e: MouseEvent<HTMLElement>) => show(r, c, n, e.currentTarget),
                    onFocus: (e: FocusEvent<HTMLElement>) => show(r, c, n, e.currentTarget),
                    onBlur: () => setHover(null),
                  };
                  const cls = `flex h-8 w-full min-w-[56px] items-center justify-center rounded-[4px] tabular-nums ${
                    n > 0 ? (dark ? "text-white" : "text-text") : "border border-border bg-surface text-neutral"
                  }`;
                  return (
                    <td key={c.id} className="p-0">
                      {onCellClick && n > 0 ? (
                        <button
                          type="button"
                          {...common}
                          aria-label={cellActionLabel?.(r, c, n)}
                          onClick={() => onCellClick(r, c)}
                          className={`${cls} hover:outline hover:outline-2 hover:outline-offset-1 hover:outline-text focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent`}
                          style={style}
                        >
                          {formatExact(n)}
                        </button>
                      ) : (
                        <span {...common} tabIndex={n > 0 ? 0 : undefined} className={cls} style={style}>
                          {n > 0 ? formatExact(n) : ""}
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul aria-label="Colour scale" className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-muted">
        <li className="flex items-center gap-1.5">
          <span aria-hidden className="h-3 w-5 rounded-[3px] border border-border bg-surface" />0
        </li>
        {ranges.map((range) => (
          <li key={range.from} className="flex items-center gap-1.5">
            <span aria-hidden className="h-3 w-5 rounded-[3px]" style={{ background: range.color }} />
            {range.from === range.to ? formatExact(range.from) : `${formatExact(range.from)}–${formatExact(range.to)}`}
          </li>
        ))}
      </ul>
      {hover && (
        <span
          role="tooltip"
          className="pointer-events-none fixed z-50 mt-1.5 w-max max-w-72 -translate-x-1/2 rounded bg-text px-2 py-1 text-2xs font-medium text-white"
          style={{ left: hover.x, top: hover.y }}
        >
          {tooltip(hover.row, hover.column, hover.count)}
        </span>
      )}
    </div>
  );
}
