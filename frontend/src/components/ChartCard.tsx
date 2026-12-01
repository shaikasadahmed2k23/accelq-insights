import type { ReactNode } from "react";

import type { CardState } from "../lib/cardState";
import { Card, StateBody } from "./Card";
import { ChartSkeleton } from "./Skeleton";

type ChartCardProps = {
  title: string;
  aside?: ReactNode;
  legend?: ReactNode;
  state: CardState;
  /** Plot height in px (the card adds header and legend around it). */
  height?: number;
  children: () => ReactNode;
};

/** Frame for every chart: title, fixed-height plot area with states, legend underneath. */
export function ChartCard({ title, aside, legend, state, height = 200, children }: ChartCardProps) {
  return (
    <Card className="flex flex-col">
      <header className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-[15px] font-semibold leading-6 text-text">{title}</h2>
        {aside && <div className="flex items-center gap-1.5">{aside}</div>}
      </header>
      <div style={{ height }} className="relative">
        <StateBody state={state} skeleton={<ChartSkeleton />}>
          {children}
        </StateBody>
      </div>
      {legend && state.status === "ready" && <div className="mt-2">{legend}</div>}
    </Card>
  );
}
