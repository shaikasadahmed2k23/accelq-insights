export type SeriesChip<K extends string> = { key: K; label: string; color: string };

type SeriesChipsProps<K extends string> = {
  label: string;
  series: readonly SeriesChip<K>[];
  visible: ReadonlySet<K>;
  onToggle: (key: K) => void;
};

/** Toggle chips that show / hide chart series; the last visible series can't be hidden. */
export function SeriesChips<K extends string>({ label, series, visible, onToggle }: SeriesChipsProps<K>) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-1.5">
      {series.map((s) => {
        const on = visible.has(s.key);
        const locked = on && visible.size === 1;
        return (
          <button
            key={s.key}
            type="button"
            aria-pressed={on}
            disabled={locked}
            title={locked ? "At least one series stays visible" : undefined}
            onClick={() => onToggle(s.key)}
            className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[12px] font-medium ${
              on ? "border-border bg-surface text-text" : "border-border bg-subtle text-muted"
            } ${locked ? "cursor-default" : "hover:bg-subtle"}`}
          >
            <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: on ? s.color : "var(--neutral-soft)" }} />
            {s.label}
          </button>
        );
      })}
    </div>
  );
}
