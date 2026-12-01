import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { TimeseriesPoint } from "../../api/types";
import { formatBucket, formatBucketRange, formatExact, formatPct, partialReason } from "../../lib/format";
import { ChartTooltip, type TooltipRow } from "./ChartTooltip";
import { AXIS_TICK, useChartColors } from "./useChartColors";

type PassRateLineChartProps = {
  points: readonly TimeseriesPoint[];
  /** Aligned with points by index; drawn as a dashed line. Pass only when compare is on. */
  previous?: readonly TimeseriesPoint[] | null;
  /** Makes buckets clickable (drill down to the bucket's runs). */
  onBucketClick?: (point: TimeseriesPoint) => void;
};

/** Y axis from a round number just below the lowest value, up to 100%. */
function yDomain(values: number[]): { min: number; ticks: number[] } {
  const low = values.length ? Math.min(...values) : 80;
  const step = low >= 75 ? 5 : low >= 50 ? 10 : 20;
  const min = Math.max(0, Math.floor((low - 1) / step) * step);
  const ticks: number[] = [];
  for (let t = min; t <= 100; t += step) ticks.push(t);
  return { min, ticks };
}

export function PassRateLineChart({ points, previous, onBucketClick }: PassRateLineChartProps) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);

  const rows = useMemo(
    () =>
      points.map((p, i) => {
        const next = points[i + 1];
        return {
          bucket_start: p.bucket_start,
          // Complete buckets draw the solid line; the partial bucket (and the point before it) the
          // faded dashed one, so an in-progress day never reads as a real drop.
          pass_rate: p.partial ? null : p.pass_rate,
          partial_pass_rate: p.partial || next?.partial ? p.pass_rate : null,
          previous_pass_rate: previous?.[i]?.pass_rate ?? null,
        };
      }),
    [points, previous],
  );
  const { min, ticks } = useMemo(
    () =>
      yDomain(
        rows.flatMap((r) => [r.pass_rate, r.partial_pass_rate, r.previous_pass_rate]).filter((v): v is number => v !== null),
      ),
    [rows],
  );

  const current = active === undefined ? undefined : points[active];
  const before = active === undefined ? undefined : previous?.[active];

  const tooltipRows = (): TooltipRow[] => {
    if (!current) return [];
    const out: TooltipRow[] = [
      {
        label: "Pass rate",
        value: formatPct(current.pass_rate),
        color: c.text,
        strong: true,
      },
      {
        label: "Passed / executed",
        value: `${formatExact(current.pass_count)} / ${formatExact(current.tests_executed)}`,
      },
    ];
    if (before) {
      out.push({
        label: `Previous (${formatBucketRange(before.bucket_start, before.bucket_end)})`,
        value: formatPct(before.pass_rate),
        color: c.neutral,
        dashed: true,
      });
    }
    return out;
  };

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart
        data={rows}
        margin={{ top: 6, right: 8, bottom: 0, left: 0 }}
        onMouseMove={(state) => setActive(state.activeTooltipIndex)}
        onMouseLeave={() => setActive(undefined)}
        onClick={(state) => {
          const clicked = state.activeTooltipIndex === undefined ? undefined : points[state.activeTooltipIndex];
          if (clicked && onBucketClick) onBucketClick(clicked);
        }}
        style={onBucketClick ? { cursor: "pointer" } : undefined}
      >
        <CartesianGrid vertical={false} stroke={c.border} />
        <XAxis
          dataKey="bucket_start"
          tickFormatter={formatBucket}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={{ stroke: c.text }}
          minTickGap={18}
          interval="preserveStartEnd"
        />
        <YAxis
          domain={[min, 100]}
          ticks={ticks}
          tickFormatter={(v: number) => `${v}%`}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={{ stroke: c.text }}
          width={44}
        />
        <Tooltip
          cursor={{ stroke: c.neutral, strokeWidth: 1 }}
          isAnimationActive={false}
          content={() =>
            current ? (
              <ChartTooltip
                heading={formatBucketRange(current.bucket_start, current.bucket_end)}
                rows={tooltipRows()}
                hint={
                  [current.partial ? partialReason(current.bucket_end) : null, onBucketClick ? "Click to see these runs" : null]
                    .filter(Boolean)
                    .join(" · ") || undefined
                }
              />
            ) : null
          }
        />
        {previous && (
          <Line
            dataKey="previous_pass_rate"
            className="series-previous"
            name="Previous period"
            stroke={c.neutral}
            strokeWidth={1.5}
            strokeDasharray="5 4"
            dot={false}
            activeDot={false}
            isAnimationActive={false}
          />
        )}
        <Line
          dataKey="partial_pass_rate"
          className="series-partial"
          name="In progress"
          stroke={c.text}
          strokeOpacity={0.4}
          strokeWidth={2}
          strokeDasharray="3 3"
          dot={(props: { cx?: number; cy?: number; index?: number }) =>
            props.index !== undefined && points[props.index]?.partial && props.cx !== undefined && props.cy !== undefined ? (
              <circle key={props.index} cx={props.cx} cy={props.cy} r={3} fill={c.text} fillOpacity={0.4} data-partial />
            ) : (
              <g key={props.index} />
            )
          }
          activeDot={{ r: 4.5, fill: c.text, fillOpacity: 0.4, strokeWidth: 0 }}
          isAnimationActive={false}
          connectNulls={false}
        />
        <Line
          dataKey="pass_rate"
          className="series-current"
          name="Current period"
          stroke={c.text}
          strokeWidth={2}
          dot={{ r: 3, fill: c.text, strokeWidth: 0 }}
          activeDot={{ r: 4.5, fill: c.text, strokeWidth: 0 }}
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
