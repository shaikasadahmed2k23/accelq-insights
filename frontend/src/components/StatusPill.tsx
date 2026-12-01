import type { RunStatus } from "../api/types";

export type PillStatus = RunStatus | "pass" | "fail" | "not_run" | "skipped";

const TONE: Record<PillStatus, "pass" | "fail" | "neutral"> = {
  passed: "pass",
  pass: "pass",
  failed: "fail",
  fail: "fail",
  aborted: "neutral",
  queued: "neutral",
  running: "neutral",
  not_run: "neutral",
  skipped: "neutral",
};

const LABEL: Record<PillStatus, string> = {
  passed: "Passed",
  pass: "Pass",
  failed: "Failed",
  fail: "Fail",
  aborted: "Aborted",
  queued: "Queued",
  running: "Running",
  not_run: "Not run",
  skipped: "Skipped",
};

const STYLE = {
  pass: { color: "var(--pass)", background: "color-mix(in srgb, var(--pass) 10%, var(--surface))" },
  fail: { color: "var(--fail)", background: "color-mix(in srgb, var(--fail) 10%, var(--surface))" },
  neutral: { color: "var(--text-muted)", background: "var(--subtle)" },
} as const;

/** Run / test status. Colour only for pass and fail; everything else is neutral. */
export function StatusPill({ status }: { status: PillStatus }) {
  return (
    <span
      data-status={status}
      style={STYLE[TONE[status]]}
      className="inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-2xs font-semibold"
    >
      {LABEL[status]}
    </span>
  );
}
