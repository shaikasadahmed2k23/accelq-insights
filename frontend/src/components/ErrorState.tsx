import { AlertCircle, RotateCw } from "lucide-react";

type ErrorStateProps = { message?: string; onRetry: () => void; compact?: boolean };

export function ErrorState({ message = "Couldn't load this data.", onRetry, compact = false }: ErrorStateProps) {
  return (
    <div
      role="alert"
      className={`flex h-full flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[13px] text-muted ${compact ? "py-2" : "py-8"}`}
    >
      <span className="flex items-center gap-2">
        <AlertCircle className="h-4 w-4 shrink-0" aria-hidden />
        {message}
      </span>
      <button
        type="button"
        onClick={onRetry}
        className="inline-flex items-center gap-1.5 rounded border border-border bg-surface px-2.5 py-1 font-medium text-text hover:bg-subtle"
      >
        <RotateCw className="h-3.5 w-3.5" aria-hidden />
        Retry
      </button>
    </div>
  );
}
