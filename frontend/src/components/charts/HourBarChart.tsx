import { useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { DimensionFlakiness } from "../../api/types";
import { formatExact, formatPct } from "../../lib/format";
import { ChartTooltip } from "./ChartTooltip";
import { AXIS_TICK, useChartColors } from "./useChartColors";

type HourRow = {
  hour: number;
  rate: number | null;
  item: DimensionFlakiness | undefined;
};

const pad = (h: number) => String(h).padStart(2, "0");

/** Flakiness rate for each hour 0-23 (hours with no results stay empty, not zero). */
export function HourBarChart({ items, tzLabel }: { items: readonly DimensionFlakiness[]; tzLabel: string }) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);
  const rows = useMemo<HourRow[]>(() => {
    const byHour = new Map(items.map((i) => [Number(i.value), i]));
    return Array.from({ length: 24 }, (_, hour) => {
      const item = byHour.get(hour);
      return { hour, rate: item?.flakiness_rate ?? null, item };
    });
  }, [items]);
  const row = active === undefined ? undefined : rows[active];

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={rows}
        margin={{ top: 6, right: 4, bottom: 0, left: 0 }}
        barCategoryGap="18%"
        onMouseMove={(state) => setActive(state.activeTooltipIndex)}
        onMouseLeave={() => setActive(undefined)}
      >
        <CartesianGrid vertical={false} stroke={c.border} />
        <XAxis
          dataKey="hour"
          tickFormatter={(h: number) => pad(h)}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={{ stroke: c.text }}
          interval={0}
        />
        <YAxis
          tickFormatter={(v: number) => `${v}%`}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={false}
          width={44}
          allowDecimals={false}
        />
        <Tooltip
          cursor={{ fill: c.subtle }}
          isAnimationActive={false}
          content={() =>
            row ? (
              <ChartTooltip
                heading={`${pad(row.hour)}:00–${pad(row.hour)}:59 · ${tzLabel}`}
                rows={
                  row.item
                    ? [
                        {
                          label: "Flakiness rate",
                          value: formatPct(row.item.flakiness_rate),
                          color: c.fail,
                          strong: true,
                        },
                        {
                          label: "Tests evaluated",
                          value: formatExact(row.item.tests_evaluated),
                        },
                        {
                          label: "Results",
                          value: formatExact(row.item.results),
                        },
                        {
                          label: "Fail rate",
                          value: formatPct(row.item.fail_rate),
                        },
                      ]
                    : [{ label: "Results", value: "None in this hour" }]
                }
              />
            ) : null
          }
        />
        <Bar dataKey="rate" name="Flakiness rate" fill={c.fail} radius={[2, 2, 0, 0]} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}
