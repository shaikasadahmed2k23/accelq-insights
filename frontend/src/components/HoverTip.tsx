import { useState, type ReactNode } from "react";

/**
 * Inline content with a tooltip on hover / focus. The tooltip is position: fixed, so table scroll
 * containers can't clip it (the CSS-only Tooltip can be clipped inside overflow:auto).
 */
export function HoverTip({ content, children, label }: { content: ReactNode; children: ReactNode; label?: string }) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const show = (el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setAt({ x: r.left + r.width / 2, y: r.bottom });
  };
  return (
    <span
      tabIndex={0}
      aria-label={label}
      className="inline-block cursor-default rounded-sm outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
      onMouseEnter={(e) => show(e.currentTarget)}
      onMouseLeave={() => setAt(null)}
      onFocus={(e) => show(e.currentTarget)}
      onBlur={() => setAt(null)}
    >
      {children}
      {at && (
        <span
          role="tooltip"
          className="pointer-events-none fixed z-50 mt-1.5 w-max max-w-72 -translate-x-1/2 rounded bg-text px-2 py-1 text-left text-2xs font-medium text-white"
          style={{ left: at.x, top: at.y }}
        >
          {content}
        </span>
      )}
    </span>
  );
}
