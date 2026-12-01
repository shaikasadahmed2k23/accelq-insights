import { Check, ChevronDown, Search } from "lucide-react";
import { useId, useMemo, useState } from "react";

import { Popover } from "./Popover";

export type SelectOption = { value: string; label: string; group?: string };

type MultiSelectProps = {
  label: string;
  options: SelectOption[];
  selected: readonly string[];
  onChange: (values: string[]) => void;
  /** Greyed: the current page does not use this filter (still editable for other pages). */
  dimmed?: boolean;
  loading?: boolean;
};

/** Searchable multi-select dropdown with "Clear". */
export function MultiSelect({ label, options, selected, onChange, dimmed = false, loading = false }: MultiSelectProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const listId = useId();
  const chosen = useMemo(() => new Set(selected), [selected]);

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return needle ? options.filter((o) => o.label.toLowerCase().includes(needle) || o.group?.toLowerCase().includes(needle)) : options;
  }, [options, search]);

  const toggle = (value: string) => onChange(chosen.has(value) ? selected.filter((v) => v !== value) : [...selected, value]);

  const setOpenAndReset = (next: boolean) => {
    setOpen(next);
    if (!next) setSearch("");
  };

  let lastGroup: string | undefined;

  return (
    <Popover
      open={open}
      onOpenChange={setOpenAndReset}
      align="right"
      className="w-72"
      trigger={
        <button
          type="button"
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          onClick={() => setOpenAndReset(!open)}
          className={`inline-flex h-9 min-w-[128px] items-center justify-between gap-2 rounded border border-border bg-surface px-3 text-[14px] hover:bg-subtle ${
            dimmed ? "text-neutral" : "text-text"
          }`}
        >
          <span className="flex items-center gap-1.5">
            {label}
            {selected.length > 0 && (
              <span className={`rounded-full px-1.5 text-2xs font-semibold leading-[18px] text-white ${dimmed ? "bg-neutral" : "bg-accent"}`}>
                {selected.length}
              </span>
            )}
          </span>
          <ChevronDown className="h-4 w-4 text-muted" aria-hidden />
        </button>
      }
    >
      <div className="border-b border-border p-2">
        <label className="flex items-center gap-2 rounded border border-border px-2">
          <Search className="h-3.5 w-3.5 text-muted" aria-hidden />
          <input
            autoFocus
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={`Search ${label.toLowerCase()}`}
            aria-label={`Search ${label}`}
            className="h-8 w-full bg-transparent text-[13px] outline-none placeholder:text-muted"
          />
        </label>
      </div>
      <ul id={listId} role="listbox" aria-multiselectable aria-label={label} className="max-h-64 overflow-y-auto py-1">
        {loading && <li className="px-3 py-2 text-[13px] text-muted">Loading…</li>}
        {!loading && visible.length === 0 && <li className="px-3 py-2 text-[13px] text-muted">No matches</li>}
        {visible.map((option) => {
          const showGroup = option.group !== undefined && option.group !== lastGroup;
          lastGroup = option.group;
          const isSelected = chosen.has(option.value);
          return (
            <li key={option.value} role="presentation">
              {showGroup && <div className="px-3 pb-1 pt-2 text-2xs font-semibold uppercase tracking-wide text-muted">{option.group}</div>}
              <button
                type="button"
                role="option"
                aria-selected={isSelected}
                onClick={() => toggle(option.value)}
                className="flex w-full items-center gap-2.5 px-3 py-1.5 text-left text-[13px] text-text hover:bg-subtle"
              >
                <span
                  aria-hidden
                  className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-sm border ${
                    isSelected ? "border-accent bg-accent text-white" : "border-neutral bg-surface"
                  }`}
                >
                  {isSelected && <Check className="h-3 w-3" strokeWidth={3} />}
                </span>
                <span className="truncate">{option.label}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="flex items-center justify-between border-t border-border px-3 py-2 text-[13px]">
        <button
          type="button"
          onClick={() => onChange([])}
          disabled={selected.length === 0}
          className="font-medium text-text hover:underline disabled:cursor-default disabled:text-neutral disabled:no-underline"
        >
          Clear
        </button>
        <span className="text-muted">{selected.length} selected</span>
      </div>
    </Popover>
  );
}
