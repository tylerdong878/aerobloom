"use client";

import { CartesianGrid, Line, LineChart, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";

import { LoneDot } from "@/components/lone-dot";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type ChartConfig, ChartContainer } from "@/components/ui/chart";
import type { BedReading, WateringRun } from "@/lib/client";

import type { DayAxis } from "./time";

const config = { moisture: { label: "Soil moisture", color: "var(--viz-series)" } } satisfies ChartConfig;

type Point = { t: number; moisture: number | null };

const STALE_MS = 2 * 3_600_000;

const TRIGGER: Record<WateringRun["trigger"], string> = {
  schedule: "on schedule",
  drone: "after a drone inspection",
  manual: "from the dashboard",
  sensor: "when the soil got dry",
};

/**
 * Soil moisture, averaged (by the minute up to hourly, with the range), against the bed's watering threshold, with each watering as a
 * thin vertical mark: it shows why the bed was watered and what that did.
 */
export function MoistureChart({
  readings,
  waterings,
  threshold,
  axis,
}: {
  readings: BedReading[];
  // Newest first
  waterings: WateringRun[];
  threshold: number;
  axis: DayAxis;
}) {
  const points: Point[] = readings.map((reading) => ({ t: Date.parse(reading.ts), moisture: reading.moisture_pct }));
  const measured = points.filter((point) => point.moisture !== null);
  const lastMeasured = measured.at(-1);
  const latest = lastMeasured?.moisture ?? null;
  // The bed's status only counts fresh readings, so say when an older one is from
  const stale = lastMeasured !== undefined && axis.domain[1] - lastMeasured.t > STALE_MS;
  const last = waterings[0];
  const liters = waterings.reduce((total, run) => total + run.liters, 0);

  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription>Soil moisture</CardDescription>
        <CardTitle>
          <span className="text-2xl font-semibold tabular-nums">
            {latest === null ? "–" : `${Math.round(latest)}%`}
          </span>
        </CardTitle>
        {stale && (
          <CardAction className="text-right text-xs text-muted-foreground">
            Last reading
            <br />
            {axis.moment(lastMeasured.t)}
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {measured.length === 0 ? (
          <p className="flex h-44 items-center justify-center text-center text-sm text-muted-foreground">
            No soil readings in this range. Moisture shows up once the bed&rsquo;s soil probe is connected.
          </p>
        ) : (
          <ChartContainer config={config} className="aspect-auto h-44 w-full">
            <LineChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} />
              <XAxis
                dataKey="t"
                type="number"
                scale="time"
                domain={axis.domain}
                ticks={axis.ticks}
                tickFormatter={axis.tick}
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                minTickGap={24}
              />
              <YAxis
                width={40}
                tickLine={false}
                axisLine={false}
                domain={[0, 100]}
                ticks={[0, 25, 50, 75, 100]}
                tickFormatter={(tick: number) => `${tick}%`}
              />
              {waterings.map((run) => (
                <ReferenceLine
                  key={run.id}
                  x={Date.parse(run.ts)}
                  stroke="var(--muted-foreground)"
                  strokeOpacity={0.5}
                  ifOverflow="hidden"
                />
              ))}
              <ReferenceLine
                y={threshold}
                stroke="var(--muted-foreground)"
                strokeDasharray="4 4"
                label={{
                  value: `Water below ${threshold}%`,
                  position: "insideBottomLeft",
                  fill: "var(--muted-foreground)",
                  fontSize: 11,
                }}
              />
              <Tooltip
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as Point | undefined;
                  if (!active || !point || point.moisture === null) return null;
                  return (
                    <div className="grid gap-1 rounded-lg border bg-background px-2.5 py-1.5 text-xs shadow-xl">
                      <span className="flex items-center gap-2">
                        <span className="h-0.5 w-3 rounded-full bg-(--color-moisture)" />
                        <span className="font-mono font-medium tabular-nums">{point.moisture.toFixed(0)}%</span>
                        <span className="text-muted-foreground">{axis.average}</span>
                      </span>
                      <span className="text-muted-foreground">{axis.moment(point.t)}</span>
                    </div>
                  );
                }}
              />
              <Line
                dataKey="moisture"
                stroke="var(--color-moisture)"
                strokeWidth={2}
                dot={LoneDot}
                activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }}
                isAnimationActive={false}
              />
            </LineChart>
          </ChartContainer>
        )}
        <p className="text-xs text-muted-foreground">
          <span className="mr-1.5 inline-block h-3 w-px translate-y-0.5 bg-muted-foreground/60" />
          {waterings.length === 0
            ? "No waterings in this range."
            : `${waterings.length} ${waterings.length === 1 ? "watering" : "waterings"}, ${liters.toFixed(1)} L in all. Last on ${axis.moment(Date.parse(last.ts))}, ${last.seconds} s ${TRIGGER[last.trigger]}.`}
        </p>
      </CardContent>
    </Card>
  );
}
