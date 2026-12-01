export type StackedSegment = { label: string; value: number; color: string };

type StackedBarProps = { segments: StackedSegment[]; height?: "thin" | "slim"; label?: string };

/** Horizontal 100% bar. Segment widths are proportional to their values. */
export function StackedBar({ segments, height = "thin", label }: StackedBarProps) {
  const total = segments.reduce((sum, s) => sum + s.value, 0);
  return (
    <div
      role="img"
      aria-label={label ?? segments.map((s) => `${s.label} ${s.value}`).join(", ")}
      className={`flex w-full overflow-hidden rounded-sm bg-subtle ${height === "thin" ? "h-2.5" : "h-1.5"}`}
    >
      {total > 0 &&
        segments
          .filter((s) => s.value > 0)
          .map((s) => <div key={s.label} style={{ width: `${(100 * s.value) / total}%`, background: s.color }} />)}
    </div>
  );
}
