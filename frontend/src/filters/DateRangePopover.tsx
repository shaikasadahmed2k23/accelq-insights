import { useState, type FormEvent } from "react";

type DateRangeFormProps = {
  initialFrom: string | null;
  initialTo: string | null;
  onApply: (from: string, to: string) => void;
  onCancel: () => void;
};

const todayIso = () => new Date().toISOString().slice(0, 10);
const daysAgoIso = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);

/** Body of the "Custom" range popover: inclusive UTC dates, like the API. */
export function DateRangeForm({ initialFrom, initialTo, onApply, onCancel }: DateRangeFormProps) {
  const [from, setFrom] = useState(initialFrom ?? daysAgoIso(13));
  const [to, setTo] = useState(initialTo ?? todayIso());
  const invalid = !from || !to || from > to;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!invalid) onApply(from, to);
  };

  const input = "h-9 w-full rounded border border-border bg-surface px-2 text-[13px] text-text";

  return (
    <form onSubmit={submit} className="w-72 space-y-3 p-3" aria-label="Custom date range">
      <div className="grid grid-cols-2 gap-2">
        <label className="space-y-1 text-2xs font-medium text-muted">
          <span>From</span>
          <input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} className={input} required />
        </label>
        <label className="space-y-1 text-2xs font-medium text-muted">
          <span>To</span>
          <input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} className={input} required />
        </label>
      </div>
      <p className="text-2xs text-muted">Dates are whole UTC days, both inclusive.</p>
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className="h-8 rounded border border-border px-3 text-[13px] font-medium hover:bg-subtle">
          Cancel
        </button>
        <button
          type="submit"
          disabled={invalid}
          className="h-8 rounded bg-accent px-3 text-[13px] font-medium text-white hover:bg-accent-hover disabled:bg-neutral"
        >
          Apply
        </button>
      </div>
    </form>
  );
}
