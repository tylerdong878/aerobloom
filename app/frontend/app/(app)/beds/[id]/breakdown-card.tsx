"use client";

import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { columnGap, formatMetric, metricColour } from "@/lib/analyses";
import type { AnalysisInfo, Inspection, Metric, Region } from "@/lib/client";
import { cn } from "@/lib/utils";

import type { DayAxis } from "./time";

type Column = { photo: Inspection; values: Record<string, number>; total: number };

/**
 * An analysis whose metrics are parts of one whole, such as fruit by ripeness: a stacked
 * column per photo, evenly spaced so a season of weekly photos stays readable, and a
 * legend with the chosen photo's figures. Hovering a column breaks each metric into its
 * finer grades, such as the USDA's six for ripeness. Clicking a column chooses its photo.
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
  const columns: Column[] = photos.flatMap((photo) => {
    const result = photo.analyses[analysis.key];
    if (!result || Object.values(result.metrics).every((value) => value === null)) return [];
    const values = Object.fromEntries(analysis.metrics.map((m) => [m.key, result.metrics[m.key] ?? 0]));
    return [{ photo, values, total: Object.values(values).reduce((sum, value) => sum + value, 0) }];
  });
  const top = Math.max(1, ...columns.map((column) => column.total));
  const shown = columns.find((column) => column.photo.id === selectedId);
  const note = photos.find((photo) => photo.id === selectedId)?.analyses[analysis.key]?.note;
  const series = analysis.metrics.map((metric, position) => ({
    metric,
    colour: metricColour(analysis.key, metric.key, position),
  }));

  return (
    // Grows into any height its column has spare, the chart taking it
    <Card size="sm" className="flex-1">
      <CardHeader>
        <CardDescription title={analysis.description}>{analysis.label}</CardDescription>
        {/* The legend, carrying the chosen photo's figures so they're readable without hovering */}
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {series.map(({ metric, colour }) => (
            <li key={metric.key} className="flex items-center gap-1.5">
              <span className="size-2.5 rounded-full" style={{ background: colour }} />
              <span className="text-muted-foreground">{metric.label}</span>
              <span className="font-semibold tabular-nums">
                {shown ? formatMetric(shown.values[metric.key], metric) : "–"}
              </span>
            </li>
          ))}
        </ul>
        {note && <p className="text-xs text-muted-foreground">{note}</p>}
      </CardHeader>
      <CardContent className="flex flex-1 flex-col">
        {columns.length === 0 ? (
          <p className="flex min-h-44 flex-1 items-center justify-center text-sm text-muted-foreground">
            No inspections in this range.
          </p>
        ) : (
          <div className="flex min-h-44 flex-1 flex-col gap-2">
            <div className="flex min-h-0 flex-1 gap-2">
              {/* The scale: the most in any one photo, half that, and none */}
              <div className="flex w-5 flex-col justify-between text-right text-xs text-muted-foreground tabular-nums">
                <span className="-translate-y-1/2">{top}</span>
                <span>{top > 1 && Number.isInteger(top / 2) ? top / 2 : ""}</span>
                <span className="translate-y-1/2">0</span>
              </div>
              <div className={cn("relative flex min-w-0 flex-1 overflow-hidden border-b", columnGap(columns.length))} role="listbox" aria-label={`${analysis.label} in each photo, oldest first`}>
                <div className="pointer-events-none absolute inset-x-0 top-0 border-t border-dashed" />
                <div className="pointer-events-none absolute inset-x-0 top-1/2 border-t border-dashed" />
                {columns.map((column) => (
                  <PhotoColumn
                    key={column.photo.id}
                    column={column}
                    analysis={analysis}
                    series={series}
                    top={top}
                    when={axis.moment(Date.parse(column.photo.ts))}
                    selected={column.photo.id === selectedId}
                    onSelect={() => onSelect(column.photo.id)}
                  />
                ))}
              </div>
            </div>
            <div className="flex justify-between pl-7 text-xs text-muted-foreground tabular-nums">
              <span>{axis.day(Date.parse(columns[0].photo.ts))}</span>
              {columns.length > 1 && <span>{axis.day(Date.parse(columns.at(-1)!.photo.ts))}</span>}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function PhotoColumn({
  column,
  analysis,
  series,
  top,
  when,
  selected,
  onSelect,
}: {
  column: Column;
  analysis: AnalysisInfo;
  series: { metric: Metric; colour: string }[];
  top: number;
  when: string;
  selected: boolean;
  onSelect: () => void;
}) {
  const regions = column.photo.analyses[analysis.key]?.regions ?? [];
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <button
            type="button"
            role="option"
            aria-selected={selected}
            aria-label={`${when}: ${series.map(({ metric }) => `${metric.label} ${formatMetric(column.values[metric.key], metric)}`).join(", ")}`}
            onClick={onSelect}
            className={cn(
              "relative flex max-w-10 min-w-0 flex-1 cursor-pointer flex-col justify-end rounded-t-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              // A band behind the chosen photo's column: dimming the others would change what their colours mean
              selected ? "bg-muted-foreground/25" : "hover:bg-muted",
            )}
          />
        }
      >
        {/* Least first from the bottom, with a surface-coloured gap between parts */}
        <span className="flex flex-col-reverse gap-0.5 overflow-hidden rounded-t-sm" style={{ height: `${(column.total / top) * 100}%` }}>
          {series.map(({ metric, colour }) =>
            column.values[metric.key] > 0 ? (
              <span key={metric.key} style={{ flexGrow: column.values[metric.key], background: colour }} />
            ) : null,
          )}
        </span>
      </TooltipTrigger>
      <TooltipContent className="flex-col items-stretch gap-1">
        {series.toReversed().map(({ metric, colour }) => (
          <span key={metric.key} className="grid gap-0.5">
            <span className="flex items-center gap-1.5">
              <span className="size-2 rounded-full" style={{ background: colour }} />
              <span>{metric.label}</span>
              <span className="ml-auto pl-3 font-mono tabular-nums">{formatMetric(column.values[metric.key], metric)}</span>
            </span>
            {gradeCounts(metric, regions).map(({ label, count }) => (
              <span key={label} className="flex pl-3.5 opacity-70">
                <span>{label}</span>
                <span className="ml-auto pl-3 font-mono tabular-nums">{count}</span>
              </span>
            ))}
          </span>
        ))}
        <span className="opacity-70">{when} · click to open</span>
      </TooltipContent>
    </Tooltip>
  );
}

/** How many of a metric's regions are in each of its finer grades, leaving out empty ones,
 * and none when they'd only repeat the metric (every green tomato fully green). */
function gradeCounts(metric: Metric, regions: Region[]) {
  const counts = (metric.grades ?? []).flatMap((grade) => {
    const count = regions.filter((region) => region.metric === metric.key && region.grade === grade.key).length;
    return count ? [{ label: grade.label, count }] : [];
  });
  return counts.length === 1 && counts[0].label === metric.label ? [] : counts;
}
