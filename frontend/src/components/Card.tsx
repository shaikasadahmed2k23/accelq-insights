import type { ReactNode } from "react";

import type { CardState } from "../lib/cardState";
import { EmptyState } from "./EmptyState";
import { ErrorState } from "./ErrorState";

type CardProps = { children: ReactNode; className?: string; padded?: boolean };

export function Card({ children, className = "", padded = true }: CardProps) {
  return <section className={`rounded border border-border bg-surface ${padded ? "px-4 py-3.5" : ""} ${className}`}>{children}</section>;
}

type StateBodyProps = { state: CardState; skeleton: ReactNode; children: () => ReactNode; compact?: boolean };

/** Renders the skeleton / error / empty state, or the content once ready. */
export function StateBody({ state, skeleton, children, compact = false }: StateBodyProps) {
  switch (state.status) {
    case "loading":
      return <>{skeleton}</>;
    case "error":
      return <ErrorState onRetry={state.onRetry} message={state.message} compact={compact} />;
    case "empty":
      return <EmptyState reason={state.reason} compact={compact} action={state.action} />;
    case "ready":
      return <>{children()}</>;
  }
}
