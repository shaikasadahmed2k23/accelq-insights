import type { ReactNode } from "react";

type TooltipProps = { content: ReactNode; children: ReactNode; align?: "left" | "center" | "right"; className?: string };

/** Hover / focus tooltip. Text-only, so it needs no positioning library. */
export function Tooltip({ content, children, align = "center", className = "" }: TooltipProps) {
  const position = { left: "left-0", center: "left-1/2 -translate-x-1/2", right: "right-0" }[align];
  return (
    <span className={`group relative inline-flex ${className}`}>
      {children}
      <span
        role="tooltip"
        className={`pointer-events-none invisible absolute top-full z-40 mt-1.5 w-max max-w-64 rounded bg-text px-2 py-1 text-2xs font-medium text-white group-focus-within:visible group-hover:visible ${position}`}
      >
        {content}
      </span>
    </span>
  );
}
