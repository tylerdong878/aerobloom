"use client";

import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { columnGap } from "@/lib/analyses";
import type { AnalysisInfo, Inspection } from "@/lib/client";
import { cn } from "@/lib/utils";

import type { DayAxis } from "./time";

// How many of a photo's colours the legend and tooltip name
const NAMED = 4;

/** One part of a photo's palette: a metric's share, in the colour it was. */
type Band = { key: string; share: number; colour: string; name: string };

/**
 * An analysis whose metrics are shares of one whole, each in the colour the photo
 * actually had for it, such as the leaves' colours: a column per photo, evenly spaced and
 * filled with those colours, stacked in the same order every time so bands line up from
 * photo to photo. Nothing is coloured as good or bad: a purple basil's column is purple.
 * Clicking a column chooses its photo.
 */
export function PaletteCard({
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
  const columns = photos.flatMap((photo) => {
    const bands = bandsOf(photo, analysis);
    return bands.length ? [{ photo, bands }] : [];
  });
  const shown = columns.find((column) => column.photo.id === selectedId);
  const note = photos.find((photo) => photo.id === selectedId)?.analyses[analysis.key]?.note;

  return (
    // Grows into any height its column has spare, the chart taking it
    <Card size="sm" className="flex-1">
      <CardHeader>
        <CardDescription title={analysis.description}>{analysis.label}</CardDescription>
        {/* The chosen photo's main colours, so they're readable without hovering */}
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {shown ? (
            named(shown.bands).map((band) => (
              <li key={band.name} className="flex items-center gap-1.5">
                <Dot colour={band.colour} />
                <span className="text-muted-foreground">{band.name}</span>
                <span className="font-semibold tabular-nums">{Math.round(band.share)}%</span>
              </li>
            ))
          ) : (
            <li className="text-muted-foreground">–</li>
          )}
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
            <div className={cn("flex min-h-0 flex-1 overflow-hidden", columnGap(columns.length))} role="listbox" aria-label={`${analysis.label} in each photo, oldest first`}>
              {columns.map(({ photo, bands }) => {
                const isSelected = photo.id === selectedId;
                const when = axis.moment(Date.parse(photo.ts));
                const colours = named(bands);
                return (
                  <Tooltip key={photo.id}>
                    <TooltipTrigger
                      render={
                        <button
                          type="button"
                          role="option"
                          aria-selected={isSelected}
                          aria-label={`${when}: ${colours.map((band) => `${band.name} ${Math.round(band.share)}%`).join(", ")}`}
                          onClick={() => onSelect(photo.id)}
                          className={cn(
                            "flex max-w-10 min-w-0 flex-1 cursor-pointer flex-col overflow-hidden rounded-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                            // The chosen photo's column, ringed rather than its colours changed
                            isSelected && "ring-2 ring-foreground ring-offset-2 ring-offset-card",
                          )}
                        />
                      }
                    >
                      {bands.map((band) => (
                        <span key={band.key} style={{ flexGrow: band.share, background: band.colour }} />
                      ))}
                    </TooltipTrigger>
                    <TooltipContent className="flex-col items-stretch gap-1">
                      {colours.map((band) => (
                        <span key={band.name} className="flex items-center gap-1.5">
                          <Dot colour={band.colour} />
                          <span>{band.name}</span>
                          <span className="ml-auto pl-3 font-mono tabular-nums">{Math.round(band.share)}%</span>
                        </span>
                      ))}
                      <span className="opacity-70">{when} · click to open</span>
                    </TooltipContent>
                  </Tooltip>
                );
              })}
            </div>
            <div className="flex justify-between text-xs text-muted-foreground tabular-nums">
              <span>{axis.day(Date.parse(columns[0].photo.ts))}</span>
              {columns.length > 1 && <span>{axis.day(Date.parse(columns.at(-1)!.photo.ts))}</span>}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function Dot({ colour }: { colour: string }) {
  // A thin ring keeps a dark or pale colour visible on any background
  return <span className="size-2.5 shrink-0 rounded-full ring-1 ring-current/30" style={{ background: colour }} />;
}

/** A photo's bands in the analysis's order, as shares of what was measured. Empty for a
 * result without colours, such as one from before the analysis had them. */
function bandsOf(photo: Inspection, analysis: AnalysisInfo): Band[] {
  const result = photo.analyses[analysis.key];
  if (!result?.swatches) return [];
  const bands = analysis.metrics.flatMap((metric) => {
    const share = result.metrics[metric.key];
    const swatch = result.swatches?.[metric.key];
    return share && swatch ? [{ key: metric.key, share, ...swatch }] : [];
  });
  const total = bands.reduce((sum, band) => sum + band.share, 0);
  return bands.map((band) => ({ ...band, share: (band.share / total) * 100 }));
}

/** The main colours by name, largest first: bands that look alike, such as two of "olive
 * green", count as one, in the colour of the larger. */
function named(bands: Band[]): Band[] {
  const byName = new Map<string, Band>();
  for (const band of [...bands].sort((a, b) => b.share - a.share)) {
    const seen = byName.get(band.name);
    byName.set(band.name, seen ? { ...seen, share: seen.share + band.share } : band);
  }
  return [...byName.values()].sort((a, b) => b.share - a.share).slice(0, NAMED);
}
