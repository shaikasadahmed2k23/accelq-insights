import type { ReactNode } from "react";

import type { CardState } from "../lib/cardState";
import { Card, StateBody } from "./Card";
import { Skeleton } from "./Skeleton";

type MetricCardProps = {
  title: string;
  /** Right-aligned metadata pills next to the title (scope note, source badge). */
  aside?: ReactNode;
  /** Bottom row (secondary text, scope notes); shown once the card has data. */
  footer?: ReactNode;
  state: CardState;
  children: () => ReactNode;
  className?: string;
};

export function MetricCard({ title, aside, footer, state, children, className = "" }: MetricCardProps) {
  return (
    <Card className={`flex min-h-[124px] flex-col ${className}`}>
      <header className="mb-1.5 flex items-start justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">{title}</h2>
        {aside && <div className="flex items-center gap-1.5 pt-0.5">{aside}</div>}
      </header>
      <div className="flex flex-1 flex-col justify-center">
        <StateBody
          state={state}
          compact
          skeleton={
            <div className="space-y-2.5">
              <Skeleton className="h-8 w-40" />
              <Skeleton className="h-3.5 w-56" />
            </div>
          }
        >
          {children}
        </StateBody>
      </div>
      {footer && state.status === "ready" && <div className="mt-2 flex items-center justify-between gap-2">{footer}</div>}
    </Card>
  );
}
