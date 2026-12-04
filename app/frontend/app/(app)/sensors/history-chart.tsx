"use client";

import { Area, CartesianGrid, ComposedChart, Line, Tooltip, XAxis, YAxis } from "recharts";

import { LoneDot } from "@/components/lone-dot";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type ChartConfig, ChartContainer } from "@/components/ui/chart";

import { extent, type Row, type TimeFormat } from "./history";

type Key = "temperature_f" | "humidity_percent" | "pressure_hpa" | "light_clear";
type BandKey = "temperatureBand" | "humidityBand";

const config = { value: { label: "Average", color: "var(--viz-series)" } } satisfies ChartConfig;

/**
 * One measure over time: a 2px line of each stretch's average, and for the air the
 * stretch's lowest-to-highest as a faint band behind it. Empty stretches leave a gap.
 * The header has the latest reading and the range's low and high.
 */
export function HistoryChart({
  title,
  rows,
  value,
  band,
  unit,
  digits,
  latest,
  time,
  zeroBased = false,
}: {
  title: string;
  rows: Row[];
  value: Key;
  band?: BandKey;
  unit: string;
  digits: number;
  latest: number | null;
  time: TimeFormat;
  /** Start the y-axis at 0, for counts; otherwise it fits the data. */
  zeroBased?: boolean;
}) {
  const format = (number: number) => `${number.toFixed(digits)}${unit}`;
  const range = band
    ? extent(rows, (row) => row[band]?.[0] ?? null, (row) => row[band]?.[1] ?? null)
    : extent(rows, (row) => row[value]);

  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription>{title}</CardDescription>
        <CardTitle>
          <span className="text-2xl font-semibold tabular-nums">{latest === null ? "–" : format(latest)}</span>
        </CardTitle>
        <CardAction className="text-right text-xs text-muted-foreground tabular-nums">
          {range && (
            <>
              <div>Low {format(range.min)}</div>
              <div>High {format(range.max)}</div>
            </>
          )}
        </CardAction>
      </CardHeader>
      <CardContent>
        <ChartContainer config={config} className="aspect-auto h-44 w-full">
          <ComposedChart data={rows} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} />
            <XAxis
              dataKey="t"
              type="number"
              scale="time"
              domain={["dataMin", "dataMax"]}
              ticks={time.ticks(rows)}
              tickFormatter={time.tick}
              tickLine={false}
              axisLine={false}
              tickMargin={8}
              minTickGap={24}
            />
            <YAxis
              width={44}
              tickLine={false}
              axisLine={false}
              tickMargin={4}
              domain={zeroBased ? [0, "auto"] : ["auto", "auto"]}
              // Compact past 10,000 ("30K"), so big light counts fit the axis
              tickFormatter={(tick: number) =>
                tick.toLocaleString([], {
                  maximumFractionDigits: digits,
                  notation: Math.abs(tick) >= 10_000 ? "compact" : "standard",
                })
              }
            />
            <Tooltip
              isAnimationActive={false}
              content={({ active, payload }) => {
                const row = payload?.[0]?.payload as Row | undefined;
                if (!active || !row) return null;
                return <Readout row={row} value={value} band={band} format={format} time={time} />;
              }}
            />
            {band && (
              <Area
                dataKey={band}
                stroke="none"
                fill="var(--color-value)"
                fillOpacity={0.15}
                isAnimationActive={false}
                activeDot={false}
                tooltipType="none"
              />
            )}
            <Line
              dataKey={value}
              stroke="var(--color-value)"
              strokeWidth={2}
              dot={LoneDot}
              // 8px across, ringed in the card's color so it stands off the line
              activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ChartContainer>
      </CardContent>
    </Card>
  );
}

/** The tooltip: the value first and strongest, then the stretch's range and time. */
function Readout({
  row,
  value,
  band,
  format,
  time,
}: {
  row: Row;
  value: Key;
  band?: BandKey;
  format: (number: number) => string;
  time: TimeFormat;
}) {
  const average = row[value];
  const spread = band ? row[band] : null;
  return (
    <div className="grid min-w-36 gap-1 rounded-lg border bg-background px-2.5 py-1.5 text-xs shadow-xl">
      <div className="flex items-center gap-2">
        <span className="h-0.5 w-3 rounded-full bg-(--color-value)" />
        <span className="font-mono font-medium tabular-nums">
          {average === null ? "No readings" : format(average)}
        </span>
        {average !== null && <span className="text-muted-foreground">average</span>}
      </div>
      {spread && (
        <div className="text-muted-foreground tabular-nums">
          {format(spread[0])} to {format(spread[1])}
        </div>
      )}
      <div className="text-muted-foreground">
        {time.stretch(row.t)}
        {row.readings > 0 && ` · ${row.readings} readings`}
      </div>
    </div>
  );
}
