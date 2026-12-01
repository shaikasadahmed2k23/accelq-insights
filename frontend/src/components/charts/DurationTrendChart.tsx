import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { TrendPoint } from "../../api/types";
import { formatAxisDuration, formatDateTime, formatDuration, humanize } from "../../lib/format";
import { ChartTooltip } from "./ChartTooltip";
import { AXIS_TICK, useChartColors } from "./useChartColors";

type DurationTrendChartProps = {
  points: readonly TrendPoint[];
  /** Dashed horizontal reference line, labelled "p90". */
  p90: number | null;
  onPointClick?: (point: TrendPoint) => void;
};

const dayLabel = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "2-digit",
});

/** Round minute ticks for a duration axis. */
function minuteTicks(max: number): number[] {
  const minutes = Math.max(1, max / 60);
  const step = [1, 2, 5, 10, 15, 30, 60, 120].find((s) => minutes / s <= 5) ?? 240;
  const ticks: number[] = [];
  for (let m = 0; m <= minutes + step; m += step) ticks.push(m * 60);
  return ticks;
}

/** Duration per regression run in time order, queue time as a muted second series. */
export function DurationTrendChart({ points, p90, onPointClick }: DurationTrendChartProps) {
  const c = useChartColors();
  const [active, setActive] = useState<number | undefined>(undefined);
  const rows = useMemo(
    () =>
      points.map((p, i) => ({
        i,
        duration: p.duration_seconds,
        queue: p.queue_seconds,
        started_at: p.started_at,
      })),
    [points],
  );
  const ticks = useMemo(() => {
    const max = Math.max(p90 ?? 0, ...rows.map((r) => Math.max(r.duration ?? 0, r.queue ?? 0)));
    return minuteTicks(max);
  }, [rows, p90]);
  const point = active === undefined ? undefined : points[active];

  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart
        data={rows}
        margin={{ top: 10, right: 30, bottom: 0, left: 0 }}
        onMouseMove={(state) => setActive(state.activeTooltipIndex)}
        onMouseLeave={() => setActive(undefined)}
        onClick={(state) => {
          const clicked = state.activeTooltipIndex === undefined ? undefined : points[state.activeTooltipIndex];
          if (clicked && onPointClick) onPointClick(clicked);
        }}
        style={onPointClick ? { cursor: "pointer" } : undefined}
      >
        <CartesianGrid vertical={false} stroke={c.border} />
        <XAxis
          dataKey="i"
          tickFormatter={(i: number) => {
            const at = rows[i]?.started_at;
            return at ? dayLabel.format(new Date(at)) : "";
          }}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={{ stroke: c.text }}
          minTickGap={24}
          interval="preserveStartEnd"
        />
        <YAxis
          ticks={ticks}
          domain={[0, ticks[ticks.length - 1] ?? "auto"]}
          tickFormatter={formatAxisDuration}
          tick={{ ...AXIS_TICK, fill: c.text }}
          tickLine={false}
          axisLine={false}
          width={62}
        />
        <Tooltip
          cursor={{ stroke: c.neutral, strokeWidth: 1 }}
          isAnimationActive={false}
          content={() =>
            point ? (
              <ChartTooltip
                heading={formatDateTime(point.started_at)}
                rows={[
                  {
                    label: "Duration",
                    value: formatDuration(point.duration_seconds),
                    color: c.text,
                    strong: true,
                  },
                  {
                    label: "Queue time",
                    value: formatDuration(point.queue_seconds),
                    color: c.neutral,
                  },
                  { label: "Status", value: humanize(point.status) },
                ]}
                hint={onPointClick ? "Click to open this run" : undefined}
              />
            ) : null
          }
        />
        {p90 !== null && (
          <ReferenceLine
            y={p90}
            stroke={c.muted}
            strokeDasharray="5 4"
            label={{
              value: "p90",
              position: "right",
              fill: c.muted,
              fontSize: 12,
            }}
            ifOverflow="extendDomain"
          />
        )}
        <Line
          dataKey="queue"
          name="Queue time"
          stroke={c.neutral}
          strokeWidth={1.5}
          dot={false}
          activeDot={{ r: 3.5, fill: c.neutral, strokeWidth: 0 }}
          isAnimationActive={false}
          connectNulls
        />
        <Line
          dataKey="duration"
          name="Duration"
          stroke={c.text}
          strokeWidth={2}
          dot={{ r: 2.5, fill: c.text, strokeWidth: 0 }}
          activeDot={{ r: 4.5, fill: c.text, strokeWidth: 0 }}
          isAnimationActive={false}
          connectNulls
        />
      </LineChart>
    </ResponsiveContainer>
  );
}
