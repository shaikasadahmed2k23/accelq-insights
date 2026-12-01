import { useState } from "react";
import { Link, useLocation } from "react-router-dom";

import type { TimelineEntry } from "../api/types";
import { formatDateTime } from "../lib/format";

const STATUS_LABEL: Record<TimelineEntry["status"], string> = {
  pass: "Pass",
  fail: "Fail",
  not_run: "Not run",
  skipped: "Skipped",
};

function fill(entry: TimelineEntry): string {
  if (entry.is_outage) return "var(--neutral)";
  if (entry.status === "pass") return "var(--pass)";
  if (entry.status === "fail") return "var(--fail)";
  return "var(--neutral)";
}

function describe(entry: TimelineEntry): string {
  const build = entry.build_version ? `Build ${entry.build_version}` : "No build";
  const base = `${formatDateTime(entry.started_at)} · ${STATUS_LABEL[entry.status]} · ${build}`;
  return entry.is_outage ? `Outage run, excluded · ${base}` : base;
}

type Hover = { entry: TimelineEntry; x: number; y: number };

/**
 * One square per run, oldest to newest left to right. Each square opens its run. The tooltip is
 * position: fixed so the table's horizontal scroll container can't clip it.
 */
export function TimelineStrip({ entries, label }: { entries: readonly TimelineEntry[]; label: string }) {
  const { search } = useLocation();
  const [hover, setHover] = useState<Hover | null>(null);

  const show = (entry: TimelineEntry, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setHover({ entry, x: r.left + r.width / 2, y: r.bottom });
  };

  return (
    <div role="list" aria-label={label} className="flex flex-wrap items-center gap-[3px]" onMouseLeave={() => setHover(null)}>
      {entries.map((e) => (
        <Link
          key={e.run_id}
          role="listitem"
          to={{ pathname: `/executions/runs/${e.run_id}`, search }}
          aria-label={`${describe(e)}: open run`}
          data-run-id={e.run_id}
          data-status={e.status}
          data-outage={e.is_outage || undefined}
          onMouseEnter={(ev) => show(e, ev.currentTarget)}
          onFocus={(ev) => show(e, ev.currentTarget)}
          onBlur={() => setHover(null)}
          className="block h-3 w-3 shrink-0 rounded-[2px] hover:scale-125 focus-visible:scale-125 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-accent"
          style={{ background: fill(e), boxShadow: e.is_outage ? "inset 0 0 0 1px var(--fail)" : undefined }}
        />
      ))}
      {hover && (
        <span
          role="tooltip"
          className="pointer-events-none fixed z-50 mt-1.5 w-max max-w-72 -translate-x-1/2 rounded bg-text px-2 py-1 text-2xs font-medium text-white"
          style={{ left: hover.x, top: hover.y }}
        >
          {hover.entry.is_outage && <span className="block">Outage run, excluded</span>}
          <span className="block">
            {formatDateTime(hover.entry.started_at)} · {STATUS_LABEL[hover.entry.status]}
          </span>
          <span className="block opacity-80">{hover.entry.build_version ? `Build ${hover.entry.build_version}` : "No build version"}</span>
        </span>
      )}
    </div>
  );
}
