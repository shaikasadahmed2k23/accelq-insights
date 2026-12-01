import { useMemo } from "react";

import { token } from "../../lib/tokens";

/** Concrete colours for Recharts, read once from the CSS tokens. */
export function useChartColors() {
  return useMemo(
    () => ({
      text: token("text"),
      muted: token("text-muted"),
      border: token("border"),
      subtle: token("subtle"),
      pass: token("pass"),
      fail: token("fail"),
      neutral: token("neutral"),
      neutralSoft: token("neutral-soft"),
    }),
    [],
  );
}

export const AXIS_TICK = { fontSize: 12 } as const;
