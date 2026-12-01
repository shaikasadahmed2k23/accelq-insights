import { Inbox } from "lucide-react";

import type { EmptyAction } from "../lib/cardState";

type EmptyStateProps = { reason: string; compact?: boolean; action?: EmptyAction };

/** One-line explanation of why there is nothing to show. */
export function EmptyState({ reason, compact = false, action }: EmptyStateProps) {
  return (
    <div className={`flex h-full flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[13px] text-muted ${compact ? "py-2" : "py-8"}`}>
      <span className="flex items-center gap-2">
        <Inbox className="h-4 w-4 shrink-0" aria-hidden />
        <span>{reason}</span>
      </span>
      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="rounded border border-border bg-surface px-2.5 py-1 font-medium text-text hover:bg-subtle"
        >
          {action.label}
        </button>
      )}
    </div>
  );
}
