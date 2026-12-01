import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { TimeseriesPoint } from "../../api/types";
import { formatAxis, formatBucket, formatBucketRange, formatExact, partialReason } from "../../lib/format";
import { ChartTooltip } from "./ChartTooltip";
import { AXIS_TICK, useChartColors } from "./useChartColors";

type ExecutionsBarChartProps = {
  points: readonly TimeseriesPoint[];
  /** Makes buckets clickable (drill down to the bucket's runs). */
  onBucketClick?: (point: TimeseriesPoint) => void;
};

const PARTIAL_OPACITY = 0.4;

/** Test results per bucket, stacked pass / fail / skipped. X axis = bucket_start (UTC). */
export function ExecutionsBarChart({ points, onBucketClick }: ExecutionsBarChartProps) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);
  const point = active === undefined ? undefined : points[active];

  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart
        data={[...points]}
        margin={{ top: 6, right: 4, bottom: 0, left: 0 }}
        barCategoryGap="22%"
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
            point ? (
              <ChartTooltip
                heading={formatBucketRange(point.bucket_start, point.bucket_end)}
                rows={[
                  {
                    label: "Pass",
                    value: formatExact(point.pass_count),
                    color: c.pass,
                  },
                  {
                    label: "Fail",
                    value: formatExact(point.fail_count),
                    color: c.fail,
                  },
                  {
                    label: "Skipped",
                    value: formatExact(point.skipped_count),
                    color: c.neutralSoft,
                  },
                  ...(point.not_run_count
                    ? [
                        {
                          label: "Not run",
                          value: formatExact(point.not_run_count),
                          color: c.neutral,
                        },
                      ]
                    : []),
                  {
                    label: "Tests executed",
                    value: formatExact(point.tests_executed),
                    strong: true,
                  },
                  { label: "Runs", value: formatExact(point.runs) },
                ]}
                hint={
                  [point.partial ? partialReason(point.bucket_end) : null, onBucketClick ? "Click to see these runs" : null]
                    .filter(Boolean)
                    .join(" · ") || undefined
                }
              />
            ) : null
          }
        />
        {(
          [
            ["pass_count", "Pass", c.pass],
            ["fail_count", "Fail", c.fail],
            ["skipped_count", "Skipped", c.neutralSoft],
          ] as const
        ).map(([key, name, fill], i) => (
          <Bar
            key={key}
            dataKey={key}
            name={name}
            stackId="tests"
            fill={fill}
            radius={i === 2 ? [2, 2, 0, 0] : undefined}
            isAnimationActive={false}
          >
            {points.map((p) => (
              // A bucket still in progress (or cut short) is drawn faded.
              <Cell key={p.bucket_index} fillOpacity={p.partial ? PARTIAL_OPACITY : 1} data-partial={p.partial || undefined} />
            ))}
          </Bar>
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}
