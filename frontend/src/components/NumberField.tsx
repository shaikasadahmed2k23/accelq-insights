import { useEffect, useId, useState, type KeyboardEvent } from "react";

type NumberFieldProps = {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  /** Integer only (counts, days). */
  integer?: boolean;
  suffix?: string;
  /** Extra rule across fields ("Min runs can't exceed Last N runs"); returns an error or null. */
  validate?: (value: number) => string | null;
  /** Commit on blur / Enter (page controls), or on every valid keystroke (forms). */
  commit?: "blur" | "change";
  onCommit: (value: number) => void;
  /** Reports whether the current text is invalid, so a form can disable Save. */
  onValidity?: (valid: boolean) => void;
  width?: number;
};

function rangeError(text: string, min: number, max: number, integer: boolean): string | null {
  if (text.trim() === "") return "Required";
  const n = Number(text);
  if (!Number.isFinite(n)) return "Enter a number";
  if (integer && !Number.isInteger(n)) return "Whole number";
  if (n < min || n > max) return `${min}–${max}`;
  return null;
}

/** Compact labelled number input with inline validation. */
export function NumberField({
  label,
  value,
  min,
  max,
  step = 1,
  integer = true,
  suffix,
  validate,
  commit = "blur",
  onCommit,
  onValidity,
  width = 76,
}: NumberFieldProps) {
  const id = useId();
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);

  const error = rangeError(text, min, max, integer) ?? validate?.(Number(text)) ?? null;
  useEffect(() => onValidity?.(error === null), [error, onValidity]);

  const push = (next: string) => {
    const err = rangeError(next, min, max, integer) ?? validate?.(Number(next)) ?? null;
    if (err === null && Number(next) !== value) onCommit(Number(next));
  };

  const onKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") push(text);
    if (event.key === "Escape") setText(String(value));
  };

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-[12px] font-medium text-muted">
        {label}
      </label>
      <div className="flex items-center gap-1.5">
        <input
          id={id}
          type="number"
          inputMode={integer ? "numeric" : "decimal"}
          min={min}
          max={max}
          step={step}
          value={text}
          aria-invalid={error !== null || undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(e) => {
            setText(e.target.value);
            if (commit === "change") push(e.target.value);
          }}
          onBlur={() => (commit === "blur" ? push(text) : undefined)}
          onKeyDown={onKey}
          style={{ width }}
          className={`h-8 rounded border bg-surface px-2 text-[14px] tabular-nums text-text outline-none focus:border-accent ${
            error ? "border-fail" : "border-border"
          }`}
        />
        {suffix && <span className="text-[13px] text-muted">{suffix}</span>}
      </div>
      <p id={`${id}-error`} role={error ? "alert" : undefined} className={`min-h-4 text-2xs ${error ? "text-fail" : "text-transparent"}`}>
        {error ?? " "}
      </p>
    </div>
  );
}
