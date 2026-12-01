/** Building blocks for KPI cards (inside MetricCard): big value, muted note, compare delta. */
import type { ReactNode } from "react";

type Tone = "good" | "bad" | "muted";
export type Direction = "higher-is-better" | "lower-is-better" | "ambiguous";

/** Green / red only where the direction is unambiguous; everything else (and no change) is grey. */
function toneFor(change: number, direction: Direction): Tone {
  if (change === 0 || direction === "ambiguous") return "muted";
  return (change > 0) === (direction === "higher-is-better") ? "good" : "bad";
}

const TONE_CLASS: Record<Tone, string> = { good: "text-pass", bad: "text-fail", muted: "text-muted" };

export function KpiValue({ children }: { children: ReactNode }) {
  return <p className="text-[32px] font-bold leading-10 tracking-[-0.01em] text-text">{children}</p>;
}

export function KpiNote({ children }: { children: ReactNode }) {
  return <p className="mt-0.5 text-[13px] text-muted">{children}</p>;
}

type KpiDeltaProps = { text: string; change: number; direction: Direction; against: string };

export function KpiDelta({ text, change, direction, against }: KpiDeltaProps) {
  return (
    <p data-delta className={`mt-0.5 text-[13px] font-medium ${TONE_CLASS[toneFor(change, direction)]}`}>
      {text} <span className="font-normal text-muted">vs {against}</span>
    </p>
  );
}
