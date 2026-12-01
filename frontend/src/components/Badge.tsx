import type { ReactNode } from "react";

type BadgeProps = { children: ReactNode; tone?: "neutral" | "outline"; title?: string };

/** Small grey pill for secondary metadata ("Demo data", "All-time · ignores date range"). */
export function Badge({ children, tone = "neutral", title }: BadgeProps) {
  const toneClass = tone === "neutral" ? "bg-subtle text-muted" : "border border-border bg-surface text-muted";
  return (
    <span title={title} className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-2xs font-medium ${toneClass}`}>
      {children}
    </span>
  );
}
