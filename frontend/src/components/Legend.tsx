import type { ReactNode } from "react";

export type LegendItem = {
  label: string;
  color: string;
  value?: ReactNode;
  dashed?: boolean;
  /** Square swatch (timeline squares) instead of a dot, optionally with a 1px outline colour. */
  square?: boolean;
  outline?: string;
};

/** Colour key for charts and stacked bars. `color` is a CSS colour, normally var(--token). */
export function Legend({ items, align = "center" }: { items: LegendItem[]; align?: "left" | "center" }) {
  return (
    <ul className={`flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[13px] text-text ${align === "center" ? "justify-center" : ""}`}>
      {items.map((item) => (
        <li key={item.label} className="flex items-center gap-1.5">
          {item.dashed ? (
            <span aria-hidden className="w-4 border-t-2 border-dashed" style={{ borderColor: item.color }} />
          ) : item.square ? (
            <span
              aria-hidden
              className="h-2.5 w-2.5 rounded-[2px]"
              style={{ background: item.color, boxShadow: item.outline ? `inset 0 0 0 1px ${item.outline}` : undefined }}
            />
          ) : (
            <span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: item.color }} />
          )}
          <span>{item.label}</span>
          {item.value !== undefined && <span className="font-medium">{item.value}</span>}
        </li>
      ))}
    </ul>
  );
}
