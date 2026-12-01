export type TooltipRow = {
  label: string;
  value: string;
  color?: string;
  dashed?: boolean;
  strong?: boolean;
};

/** Tooltip body shared by all charts: a heading and aligned label/value rows. */
export function ChartTooltip({ heading, rows, hint }: { heading: string; rows: TooltipRow[]; hint?: string }) {
  return (
    <div className="min-w-[180px] rounded border border-border bg-surface px-3 py-2 text-[12px] text-text">
      <p className="mb-1.5 font-semibold">{heading}</p>
      <dl className="space-y-1">
        {rows.map((row) => (
          <div key={row.label} className="flex items-center justify-between gap-4">
            <dt className="flex items-center gap-1.5 text-muted">
              {row.color &&
                (row.dashed ? (
                  <span aria-hidden className="w-3 border-t-2 border-dashed" style={{ borderColor: row.color }} />
                ) : (
                  <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: row.color }} />
                ))}
              {row.label}
            </dt>
            <dd className={row.strong ? "font-semibold" : "font-medium"}>{row.value}</dd>
          </div>
        ))}
      </dl>
      {hint && <p className="mt-1.5 border-t border-border pt-1.5 text-muted">{hint}</p>}
    </div>
  );
}
