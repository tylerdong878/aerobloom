"use client";

import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { type ChartConfig, ChartContainer } from "@/components/ui/chart";
import type { Inspection } from "@/lib/client";

import type { DayAxis } from "./time";

const config = { plants: { label: "Plants found", color: "var(--viz-series)" } } satisfies ChartConfig;

type Point = { t: number; plants: number; id: number };

/**
 * How many plants SAM 3 found in each photo, one point per inspection. Clicking a point
 * opens that photo. Counts between inspections aren't known, so points are joined only
 * as a guide.
 */
export function PlantCountChart({
  photos,
  axis,
  selectedId,
  onSelect,
}: {
  // Oldest first
  photos: Inspection[];
  axis: DayAxis;
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  const points: Point[] = photos.map((photo) => ({
    t: Date.parse(photo.ts),
    plants: photo.plant_count ?? photo.plants.length,
    id: photo.id,
  }));
  const latest = points.at(-1);

  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription>Plants found</CardDescription>
        <CardTitle>
          <span className="text-2xl font-semibold tabular-nums">{latest ? latest.plants : "–"}</span>
        </CardTitle>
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
                tickFormatter={axis.day}
                tickLine={false}
                axisLine={false}
                tickMargin={8}
                minTickGap={24}
              />
              <YAxis width={32} tickLine={false} axisLine={false} allowDecimals={false} domain={[0, "auto"]} />
              <Tooltip
                isAnimationActive={false}
                cursor={false}
                content={({ active, payload }) => {
                  const point = payload?.[0]?.payload as Point | undefined;
                  if (!active || !point) return null;
                  return (
                    <div className="grid gap-1 rounded-lg border bg-background px-2.5 py-1.5 text-xs shadow-xl">
                      <span className="font-mono font-medium tabular-nums">
                        {point.plants} {point.plants === 1 ? "plant" : "plants"}
                      </span>
                      <span className="text-muted-foreground">{axis.moment(point.t)} · click to open</span>
                    </div>
                  );
                }}
              />
              <Line
                dataKey="plants"
                stroke="var(--color-plants)"
                strokeOpacity={0.4}
                strokeWidth={2}
                isAnimationActive={false}
                activeDot={false}
                dot={({ cx, cy, payload }: { cx?: number; cy?: number; payload?: Point }) => {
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
                        fill="var(--color-plants)"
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
