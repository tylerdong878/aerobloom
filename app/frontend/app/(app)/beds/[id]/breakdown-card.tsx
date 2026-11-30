"use client";

import { Bar, BarChart, CartesianGrid, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";

import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { ChartContainer } from "@/components/ui/chart";
import { formatMetric, metricColour } from "@/lib/analyses";
import type { AnalysisInfo, Inspection } from "@/lib/client";

import type { DayAxis } from "./time";

const BAR_PX = 14;

/** One inspection's metrics, by key, at the time of its photo. */
type Row = { t: number; id: number } & Record<string, number>;

/**
 * An analysis whose metrics are parts of one whole, such as fruit by ripeness: a stacked
 * bar per inspection, and a legend with the chosen photo's figures. Clicking a bar
 * chooses its photo.
 */
export function BreakdownCard({
  analysis,
  photos,
  axis,
  selectedId,
  onSelect,
}: {
  analysis: AnalysisInfo;
  // Oldest first
  photos: Inspection[];
  axis: DayAxis;
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  const rows: Row[] = photos.flatMap((photo) => {
    const result = photo.analyses[analysis.key];
    if (!result || Object.values(result.metrics).every((value) => value === null)) return [];
    const values = Object.fromEntries(analysis.metrics.map((m) => [m.key, result.metrics[m.key] ?? 0]));
    return [{ ...values, t: Date.parse(photo.ts), id: photo.id }];
  });
  const shown = rows.find((row) => row.id === selectedId);
  const note = photos.find((photo) => photo.id === selectedId)?.analyses[analysis.key]?.note;
  const series = analysis.metrics.map((metric, position) => ({
    metric,
    colour: metricColour(analysis.key, metric.key, position),
  }));

  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription title={analysis.description}>{analysis.label}</CardDescription>
        {/* The legend, carrying the chosen photo's figures so they're readable without hovering */}
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {series.map(({ metric, colour }) => (
            <li key={metric.key} className="flex items-center gap-1.5">
              <span className="size-2.5 rounded-full" style={{ background: colour }} />
              <span className="text-muted-foreground">{metric.label}</span>
              <span className="font-semibold tabular-nums">
                {shown ? formatMetric(shown[metric.key], metric) : "–"}
              </span>
            </li>
          ))}
        </ul>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="flex h-44 items-center justify-center text-sm text-muted-foreground">
            No inspections in this range.
          </p>
        ) : (
          <ChartContainer config={{}} className="aspect-auto h-44 w-full">
            <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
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
                padding={{ left: BAR_PX, right: BAR_PX }}
              />
              <YAxis width={40} tickLine={false} axisLine={false} allowDecimals={false} domain={[0, "auto"]} />
              <Tooltip
                isAnimationActive={false}
                cursor={{ fill: "var(--muted)", opacity: 0.6 }}
                content={({ active, payload }) => {
                  const row = payload?.[0]?.payload as Row | undefined;
                  if (!active || !row) return null;
                  return (
                    <div className="grid gap-1 rounded-lg border bg-background px-2.5 py-1.5 text-xs shadow-xl">
                      {series.toReversed().map(({ metric, colour }) => (
                        <span key={metric.key} className="flex items-center gap-1.5">
                          <span className="size-2 rounded-full" style={{ background: colour }} />
                          <span className="text-muted-foreground">{metric.label}</span>
                          <span className="ml-auto pl-3 font-mono font-medium tabular-nums">
                            {formatMetric(row[metric.key], metric)}
                          </span>
                        </span>
                      ))}
                      <span className="text-muted-foreground">{axis.moment(row.t)} · click to open</span>
                    </div>
                  );
                }}
              />
              {/* A band behind the chosen photo's bar, above the grid and below the bars (Recharts
                  layers them at -100 and 300). Dimming the other bars would change what their colours mean. */}
              {shown && (
                <ReferenceLine
                  x={shown.t}
                  stroke="var(--muted-foreground)"
                  strokeOpacity={0.25}
                  strokeWidth={BAR_PX + 8}
                  zIndex={-50}
                />
              )}
              {series.map(({ metric, colour }) => (
                <Bar
                  key={metric.key}
                  dataKey={metric.key}
                  stackId="whole"
                  fill={colour}
                  // A surface-coloured gap between segments, instead of borders
                  stroke="var(--card)"
                  strokeWidth={2}
                  barSize={BAR_PX}
                  isAnimationActive={false}
                  className="cursor-pointer"
                  onClick={(data: { payload?: Row }) => data.payload && onSelect(data.payload.id)}
                />
              ))}
            </BarChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}
