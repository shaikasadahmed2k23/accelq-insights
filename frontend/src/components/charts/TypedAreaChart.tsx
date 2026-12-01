import { useState } from "react";
import { Area, AreaChart, CartesianGrid, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { formatAxis, formatExact, PARTIAL_IN_PROGRESS } from "../../lib/format";
import { ChartTooltip, type TooltipRow } from "./ChartTooltip";
import type { ChartSeries, TypedBar } from "./TypedBarChart";
import { AXIS_TICK, useChartColors } from "./useChartColors";

type TypedAreaChartProps = {
  points: readonly TypedBar[];
  series: readonly ChartSeries[];
  partialNote?: string;
};

/**
 * Stacked areas by series (cumulative totals). The segment that reaches into a partial bucket is
 * covered by a translucent veil, so partial buckets read as faded, and the tooltip says so.
 */
export function TypedAreaChart({ points, series, partialNote = PARTIAL_IN_PROGRESS }: TypedAreaChartProps) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);
  const rows = points.map((p) => ({ label: p.label, ...p.values }));
  const point = active === undefined ? undefined : points[active];

  const veils = points.flatMap((p, i) => {
    if (!p.partial) return [];
    const neighbour = points[i === 0 ? 1 : i - 1];
    return neighbour
      ? [
          {
            key: p.key,
            x1: i === 0 ? p.label : neighbour.label,
            x2: i === 0 ? neighbour.label : p.label,
          },
        ]
      : [];
  });

  const tooltipRows = (p: TypedBar): TooltipRow[] => [
    ...[...series].reverse().map((s) => ({
      label: s.label,
      value: formatExact(p.values[s.key] ?? 0),
      color: s.color,
    })),
    {
      label: "Total",
      value: formatExact(series.reduce((sum, s) => sum + (p.values[s.key] ?? 0), 0)),
      strong: true,
    },
  ];

  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart
        data={rows}
        margin={{ top: 8, right: 12, bottom: 0, left: 0 }}
        onMouseMove={(state) => setActive(state.activeTooltipIndex)}
        onMouseLeave={() => setActive(undefined)}
      >
        <CartesianGrid vertical={false} stroke={c.border} />
        <XAxis dataKey="label" tick={{ ...AXIS_TICK, fill: c.text }} tickLine={false} axisLine={{ stroke: c.text }} />
        <YAxis
          tickFormatter={formatAxis}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={false}
          width={40}
          allowDecimals={false}
        />
        <Tooltip
          cursor={{ stroke: c.neutral, strokeWidth: 1 }}
          isAnimationActive={false}
          content={() =>
            point ? (
              <ChartTooltip
                heading={point.heading}
                rows={tooltipRows(point)}
                hint={point.partial ? (point.partialNote ?? partialNote) : undefined}
              />
            ) : null
          }
        />
        {series.map((s) => (
          <Area
            key={s.key}
            dataKey={s.key}
            name={s.label}
            stackId="stack"
            stroke={s.color}
            strokeWidth={1.5}
            fill={s.color}
            fillOpacity={0.85}
            dot={false}
            activeDot={{ r: 3, fill: s.color, strokeWidth: 0 }}
            isAnimationActive={false}
          />
        ))}
        {veils.map((v) => (
          <ReferenceArea key={v.key} x1={v.x1} x2={v.x2} fill={c.subtle} fillOpacity={0.6} stroke="none" ifOverflow="hidden" />
        ))}
      </AreaChart>
    </ResponsiveContainer>
  );
}
