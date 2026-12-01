import type { ReactNode } from "react";

import { Tooltip } from "./Tooltip";

/** `disabledReason` disables the segment and explains why in a tooltip. */
type Segment<K extends string> = { key: K; label: ReactNode; disabledReason?: string };

type SegmentedControlProps<K extends string> = {
  label: string;
  segments: readonly Segment<K>[];
  value: K;
  onSelect: (key: K) => void;
  dimmed?: boolean;
  size?: "md" | "sm";
};

export function SegmentedControl<K extends string>({
  label,
  segments,
  value,
  onSelect,
  dimmed = false,
  size = "md",
}: SegmentedControlProps<K>) {
  const sizeClass = size === "md" ? "h-9" : "h-8";
  const padClass = size === "md" ? "px-3.5 text-[14px]" : "px-3 text-[13px]";
  return (
    <div role="radiogroup" aria-label={label} className={`inline-flex ${sizeClass} items-center gap-0.5 rounded border border-border bg-surface p-0.5`}>
      {segments.map((s) => {
        const active = s.key === value;
        const disabled = s.disabledReason !== undefined;
        const activeClass = dimmed ? "bg-neutral text-white" : "bg-accent text-white";
        const button = (
          <button
            key={s.key}
            type="button"
            role="radio"
            aria-checked={active}
            aria-disabled={disabled || undefined}
            onClick={disabled ? undefined : () => onSelect(s.key)}
            className={`h-full whitespace-nowrap rounded-[6px] ${padClass} font-medium ${
              disabled
                ? "cursor-not-allowed text-neutral"
                : active
                  ? activeClass
                  : `${dimmed ? "text-neutral" : "text-text"} hover:bg-subtle`
            }`}
          >
            {s.label}
          </button>
        );
        return disabled ? (
          <Tooltip key={s.key} content={s.disabledReason} className="h-full">
            {button}
          </Tooltip>
        ) : (
          button
        );
      })}
    </div>
  );
}
