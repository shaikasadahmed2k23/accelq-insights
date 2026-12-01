import { useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { ActivePoint } from "../../api/types";
import { formatBucket, formatBucketRange, formatExact, PARTIAL_IN_PROGRESS } from "../../lib/format";
import { ChartTooltip } from "./ChartTooltip";
import type { ChartSeries } from "./TypedBarChart";
import { AXIS_TICK, useChartColors } from "./useChartColors";

export type ActiveKey = "dau" | "wau" | "mau";

/** DAU / WAU / MAU per day; only the visible series are drawn. */
export function ActiveUsersChart({
  points,
  series,
  visible,
}: {
  points: readonly ActivePoint[];
  series: readonly (ChartSeries & { key: ActiveKey })[];
  visible: ReadonlySet<ActiveKey>;
}) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);
  const point = active === undefined ? undefined : points[active];
  const shown = series.filter((s) => visible.has(s.key));
  // Today's counts are still growing: keep them off the lines (a DAU of 0 at 09:00 is not a drop)
  // and show them as faded dots, with the reason in the tooltip.
  const rows = points.map((p) => ({
    bucket_start: p.bucket_start,
    ...Object.fromEntries(
      series.flatMap((s) => [
        [s.key, p.partial ? null : p[s.key]],
        [`${s.key}_partial`, p.partial ? p[s.key] : null],
      ]),
    ),
  }));

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart
        data={rows}
        margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
        onMouseMove={(state) => setActive(state.activeTooltipIndex)}
        onMouseLeave={() => setActive(undefined)}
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
        <YAxis tick={{ ...AXIS_TICK, fill: c.text }} tickLine={false} axisLine={false} width={32} allowDecimals={false} />
        <Tooltip
          cursor={{ stroke: c.neutral, strokeWidth: 1 }}
          isAnimationActive={false}
          content={() =>
            point ? (
              <ChartTooltip
                heading={formatBucketRange(point.bucket_start, point.bucket_end)}
                rows={shown.map((s) => ({
                  label: s.label,
                  value: formatExact(point[s.key]),
                  color: s.color,
                }))}
                hint={
                  point.partial ? `${PARTIAL_IN_PROGRESS} · counts are still growing` : "WAU and MAU are trailing 7 and 30 days"
                }
              />
            ) : null
          }
        />
        {shown.map((s) => (
          <Line
            key={`${s.key}_partial`}
            dataKey={`${s.key}_partial`}
            className="series-partial"
            name={`${s.label} (in progress)`}
            stroke="none"
            dot={{ r: 3, fill: s.color, fillOpacity: 0.45, strokeWidth: 0 }}
            activeDot={{
              r: 4,
              fill: s.color,
              fillOpacity: 0.45,
              strokeWidth: 0,
            }}
            isAnimationActive={false}
            legendType="none"
          />
        ))}
        {shown.map((s) => (
          <Line
            key={s.key}
            dataKey={s.key}
            name={s.label}
            stroke={s.color}
            strokeWidth={s.key === "mau" ? 2 : 1.75}
            dot={false}
            activeDot={{ r: 3.5, fill: s.color, strokeWidth: 0 }}
            isAnimationActive={false}
            type="monotone"
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
