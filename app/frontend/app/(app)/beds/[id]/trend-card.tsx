"use client";

import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type ChartConfig, ChartContainer } from "@/components/ui/chart";

import type { DayAxis } from "./time";

const config = { value: { label: "Value", color: "var(--viz-series)" } } satisfies ChartConfig;

/** One inspection's value, at the time of its photo. */
export type TrendPoint = { t: number; value: number; id: number };

/**
 * One number per inspection over time, such as the plants found or the canopy area. The
 * figure is the chosen photo's, and clicking a point chooses that photo. Values between
 * inspections aren't known, so points are joined only as a guide.
 */
export function TrendCard({
  title,
  points,
  format,
  axis,
  selectedId,
  onSelect,
  note,
}: {
  title: string;
  // Oldest first
  points: TrendPoint[];
  format: (value: number) => string;
  axis: DayAxis;
  selectedId: number | null;
  onSelect: (id: number) => void;
  /** Why the chosen photo has no value, if it doesn't. */
  note?: string | null;
}) {
  const shown = points.find((point) => point.id === selectedId);

  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription>{title}</CardDescription>
        <CardTitle>
          <span className="text-2xl font-semibold">{shown ? format(shown.value) : "–"}</span>
        </CardTitle>
        {!shown && note && <p className="text-xs text-muted-foreground">{note}</p>}
      </CardHeader>
      <CardContent>
        {points.length === 0 ? (
          <p className="flex h-44 items-center justify-center text-sm text-muted-foreground">
            No inspections in this range.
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
              <YAxis width={40} tickLine={false} axisLine={false} allowDecimals={false} domain={[0, "auto"]} />
              <Tooltip
                isAnimationActive={false}
                cursor={false}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as TrendPoint | undefined;
                  if (!active || !point) return null;
                  return (
                    <div className="grid gap-1 rounded-lg border bg-background px-2.5 py-1.5 text-xs shadow-xl">
                      <span className="font-mono font-medium tabular-nums">{format(point.value)}</span>
                      <span className="text-muted-foreground">{axis.moment(point.t)} · click to open</span>
                    </div>
                  );
                }}
              />
              <Line
                dataKey="value"
                stroke="var(--color-value)"
                strokeOpacity={0.4}
                strokeWidth={2}
                isAnimationActive={false}
                activeDot={false}
                dot={({ cx, cy, payload }: { cx?: number; cy?: number; payload?: TrendPoint }) => {
                  if (cx === undefined || cy === undefined || !payload) return <g key="none" />;
                  const chosen = payload.id === selectedId;
                  return (
                    <g key={payload.id} className="cursor-pointer" onClick={() => onSelect(payload.id)}>
                      {/* A bigger invisible target than the mark */}
                      <circle cx={cx} cy={cy} r={12} fill="transparent" />
                      <circle
                        cx={cx}
                        cy={cy}
                        r={chosen ? 6 : 4}
                        fill="var(--color-value)"
                        stroke="var(--card)"
                        strokeWidth={2}
                      />
                    </g>
                  );
                }}
              />
            </LineChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}
