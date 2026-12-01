import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { formatAxis, formatExact, PARTIAL_IN_PROGRESS } from "../../lib/format";
import { ChartTooltip, type TooltipRow } from "./ChartTooltip";
import { AXIS_TICK, useChartColors } from "./useChartColors";

export type ChartSeries = { key: string; label: string; color: string };

export type TypedBar = {
  key: string;
  /** X-axis tick. */
  label: string;
  /** Tooltip heading. */
  heading: string;
  values: Record<string, number>;
  /** Bucket still in progress or cut short: drawn faded with a "Partial" note. */
  partial?: boolean;
  /** Overrides the chart's partial note for this bar. */
  partialNote?: string;
  /** Extra tooltip rows under the series (e.g. "Per person"). */
  extra?: TooltipRow[];
};

type TypedBarChartProps = {
  bars: readonly TypedBar[];
  series: readonly ChartSeries[];
  /** Dashed horizontal line (e.g. the average), labelled at the right. */
  reference?: { value: number; label: string } | null;
  format?: (n: number) => string;
  partialNote?: string;
  /** Stack the series (default) or place them side by side. */
  stacked?: boolean;
};

const PARTIAL_OPACITY = 0.4;

/** Bars per bucket, one colour per series; partial buckets are faded. */
export function TypedBarChart({
  bars,
  series,
  reference,
  format = formatExact,
  partialNote = PARTIAL_IN_PROGRESS,
  stacked = true,
}: TypedBarChartProps) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);
  const rows = bars.map((b) => ({ key: b.key, label: b.label, ...b.values }));
  const bar = active === undefined ? undefined : bars[active];

  const tooltipRows = (b: TypedBar): TooltipRow[] => {
    const out: TooltipRow[] = series.map((s) => ({
      label: s.label,
      value: format(b.values[s.key] ?? 0),
      color: s.color,
    }));
    if (series.length > 1 && stacked) {
      out.push({
        label: "Total",
        value: format(series.reduce((sum, s) => sum + (b.values[s.key] ?? 0), 0)),
        strong: true,
      });
    }
    return [...out, ...(b.extra ?? [])];
  };

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={rows}
        margin={{ top: 8, right: reference ? 40 : 4, bottom: 0, left: 0 }}
        barCategoryGap="22%"
        onMouseMove={(state) => setActive(state.activeTooltipIndex)}
        onMouseLeave={() => setActive(undefined)}
      >
        <CartesianGrid vertical={false} stroke={c.border} />
        <XAxis
          dataKey="label"
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={{ stroke: c.text }}
          minTickGap={12}
          interval="preserveStartEnd"
        />
        <YAxis
          tickFormatter={formatAxis}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={false}
          width={40}
          allowDecimals={false}
        />
        <Tooltip
          cursor={{ fill: c.subtle }}
          isAnimationActive={false}
          content={() =>
            bar ? (
              <ChartTooltip
                heading={bar.heading}
                rows={tooltipRows(bar)}
                hint={bar.partial ? (bar.partialNote ?? partialNote) : undefined}
              />
            ) : null
          }
        />
        {reference && (
          <ReferenceLine
            y={reference.value}
            stroke={c.muted}
            strokeDasharray="5 4"
            label={{
              value: reference.label,
              position: "right",
              fill: c.muted,
              fontSize: 12,
            }}
            ifOverflow="extendDomain"
          />
        )}
        {series.map((s, i) => (
          <Bar
            key={s.key}
            dataKey={s.key}
            name={s.label}
            stackId={stacked ? "stack" : undefined}
            fill={s.color}
            radius={!stacked || i === series.length - 1 ? [2, 2, 0, 0] : undefined}
            isAnimationActive={false}
          >
            {bars.map((b) => (
              <Cell key={b.key} fillOpacity={b.partial ? PARTIAL_OPACITY : 1} data-partial={b.partial || undefined} />
            ))}
          </Bar>
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}
