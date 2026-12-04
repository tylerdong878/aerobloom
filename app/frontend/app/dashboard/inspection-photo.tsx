"use client";

import {
  ChevronLeftIcon,
  ChevronRightIcon,
  EyeIcon,
  EyeOffIcon,
  ImageOffIcon,
  Trash2Icon,
} from "lucide-react";
import { type ReactNode, useState, useSyncExternalStore } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { metricColour, outlinePath } from "@/lib/analyses";
import type { AnalysisInfo, Inspection } from "@/lib/client";
import { cn } from "@/lib/utils";

import { ago } from "./status";

// Plants are outlined in a neutral colour, leaving colour to what the analyses measured
const PLANT_OUTLINE = "#ffffff";
// Whether the outlines show is remembered in this browser, for the overview and every bed
const OUTLINES_KEY = "aerobloom.outlines";

export function InspectionPhoto({
  inspections,
  analyses = [],
  uploading,
  error,
  now,
  onDelete,
  index: chosenIndex,
  onIndexChange,
  fill = false,
  below,
  showLegend = true,
  stretch = false,
}: {
  // Newest first
  inspections: Inspection[] | undefined;
  /** The bed's plant type's analyses, to outline what they measured, such as each tomato. */
  analyses?: AnalysisInfo[];
  uploading: boolean;
  error: string | null;
  now: number;
  onDelete: (id: number) => Promise<void>;
  /** Which photo shows, for a page that picks it elsewhere too (a timeline). Otherwise its own. */
  index?: number;
  onIndexChange?: (index: number) => void;
  /** On wide screens, grow to the height left in its column instead of a 16:9 frame. */
  fill?: boolean;
  /** Shown right under the photo, such as a filmstrip of the others. */
  below?: ReactNode;
  /** What the outlines' colours mean, under the photo. Off where the analyses' own cards
   * say it beside it, as on a bed's page. */
  showLegend?: boolean;
  /** On wide screens, grow the photo from its 16:9 frame into any height the row has
   * spare, so the card lines up with the cards beside it. */
  stretch?: boolean;
}) {
  const [ownIndex, setOwnIndex] = useState(0);
  const index = chosenIndex ?? ownIndex;
  const setIndex = onIndexChange ?? setOwnIndex;
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [outlines, setOutlines] = useOutlines();
  const count = inspections?.length ?? 0;
  const shown = inspections?.[Math.min(index, count - 1)];
  const plantCount = shown ? (shown.plant_count ?? shown.plants.length) : 0;
  // Oldest first, as the photos read left to right
  const position = count - Math.min(index, count - 1);
  const regions = shown ? measuredRegions(shown, analyses) : [];
  const legend = shown ? regionLegend(shown, analyses) : [];

  function step(by: number) {
    setIndex(Math.min(count - 1, Math.max(0, index + by)));
    setConfirming(false);
  }

  async function remove(id: number) {
    setDeleting(true);
    try {
      await onDelete(id);
      setIndex(0);
    } finally {
      setDeleting(false);
      setConfirming(false);
    }
  }

  return (
    <Card className={cn(fill && "xl:flex-1")}>
      <CardHeader>
        <CardTitle>Inspection photo</CardTitle>
      </CardHeader>
      <CardContent className={cn("flex flex-col gap-3", fill && "xl:flex-1", stretch && "lg:flex-1")}>
        <div
          className={cn(
            "group/photo relative aspect-video overflow-hidden rounded-lg bg-neutral-950 text-neutral-300",
            fill && "xl:aspect-auto xl:min-h-32 xl:flex-1",
            stretch && "lg:flex-1",
          )}
        >
          {shown?.image_url && shown.width && shown.height ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element -- served by FastAPI through the proxy */}
              <img
                src={shown.image_url}
                alt={`Bed ${shown.bed_id}, ${shown.source ?? "inspection photo"}`}
                className="absolute inset-0 size-full object-contain"
              />
              <svg
                className={cn("pointer-events-none absolute inset-0 size-full", !outlines && "hidden")}
                viewBox={`0 0 ${shown.width} ${shown.height}`}
                preserveAspectRatio="xMidYMid meet"
                aria-hidden
              >
                {shown.plants.map((plant, plantIndex) => (
                  <path
                    key={plantIndex}
                    d={outlinePath(plant.outline)}
                    fill={PLANT_OUTLINE}
                    fillOpacity={0.1}
                    stroke={PLANT_OUTLINE}
                    strokeOpacity={0.7}
                    strokeWidth={1.5}
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
                {regions.map((region, regionIndex) => (
                  <path
                    key={regionIndex}
                    d={outlinePath(region.outline)}
                    fill={region.colour}
                    fillOpacity={0.3}
                    stroke={region.colour}
                    strokeWidth={2.5}
                    vectorEffect="non-scaling-stroke"
                    // A dark halo under the stroke keeps it visible on any background
                    style={{ filter: "drop-shadow(0 0 1.5px rgb(0 0 0 / 0.8))" }}
                  />
                ))}
              </svg>
              <span className="absolute top-2 left-3 rounded-sm bg-neutral-950/70 px-1.5 font-mono text-[11px]">
                {plantCount} {plantCount === 1 ? "plant" : "plants"}
              </span>
              <button
                type="button"
                onClick={() => setOutlines(!outlines)}
                aria-pressed={outlines}
                aria-label={outlines ? "Hide outlines" : "Show outlines"}
                title={outlines ? "Hide outlines" : "Show outlines"}
                className="absolute top-2 right-2 flex size-7 items-center justify-center rounded-md bg-neutral-950/70 text-neutral-200 outline-none hover:bg-neutral-950/90 focus-visible:ring-3 focus-visible:ring-ring/50 [&_svg]:size-4"
              >
                {outlines ? <EyeIcon /> : <EyeOffIcon />}
              </button>
            </>
          ) : (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-6 text-center text-sm text-neutral-400">
              {uploading ? (
                <Spinner className="size-5" />
              ) : (
                <ImageOffIcon className="size-5" />
              )}
              <p>
                {uploading
                  ? "Finding plants…"
                  : inspections === undefined
                    ? "Loading photos…"
                    : shown
                      ? "This photo's image is missing from storage."
                      : "No photos of this bed yet."}
              </p>
              {!uploading && inspections !== undefined && !shown && (
                <p className="text-xs text-neutral-500">
                  They come from the drone&rsquo;s inspection flights. SAM 3 outlines each plant.
                </p>
              )}
            </div>
          )}
          {/* Older on the left and newer on the right, as the photos read; shown on hover,
              and always where there's no hover (a phone). Outside the image, so a photo
              whose file is missing can still be stepped past. */}
          {shown && (
            <>
              <PhotoArrow side="left" label="Older photo" disabled={index >= count - 1} onClick={() => step(1)} />
              <PhotoArrow side="right" label="Newer photo" disabled={index === 0} onClick={() => step(-1)} />
            </>
          )}
          {uploading && shown && (
            <span className="absolute inset-x-0 bottom-0 flex items-center gap-2 bg-neutral-950/80 px-3 py-1.5 text-xs">
              <Spinner className="size-3" />
              Finding plants in the new photo…
            </span>
          )}
        </div>

        {below}

        {showLegend && legend.length > 0 && (
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs" aria-label="Outlined in the photo">
            {legend.map((entry) => (
              <li key={entry.key} className="flex items-center gap-1.5">
                <span className="size-2.5 rounded-full" style={{ background: entry.colour }} />
                <span className="text-muted-foreground">{entry.label}</span>
                <span className="font-medium tabular-nums">{entry.count}</span>
              </li>
            ))}
          </ul>
        )}

        {uploading && (
          <p className="text-xs text-muted-foreground">
            Well under a second on a GPU. On a CPU it can take minutes, and the very first
            photo also waits for SAM 3 to download.
          </p>
        )}

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {shown && (
          <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span className="min-w-0 truncate">
              {now > 0 && ago(shown.ts, now)}
              {shown.source && ` · ${shown.source}`}
            </span>
            <span className="flex shrink-0 items-center gap-1">
              {confirming ? (
                <>
                  <Button variant="ghost" size="xs" onClick={() => setConfirming(false)}>
                    Keep
                  </Button>
                  <Button
                    variant="destructive"
                    size="xs"
                    disabled={deleting}
                    onClick={() => remove(shown.id)}
                  >
                    Delete photo
                  </Button>
                </>
              ) : (
                <>
                  <span className={cn("tabular-nums", count < 2 && "hidden")}>
                    {position} of {count}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    onClick={() => setConfirming(true)}
                    aria-label="Delete this photo"
                  >
                    <Trash2Icon />
                  </Button>
                </>
              )}
            </span>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function PhotoArrow({
  side,
  label,
  disabled,
  onClick,
}: {
  side: "left" | "right";
  label: string;
  disabled: boolean;
  onClick: () => void;
}) {
  if (disabled) return null;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={cn(
        "absolute top-1/2 flex size-8 -translate-y-1/2 items-center justify-center rounded-full bg-neutral-950/70 text-neutral-100 opacity-0 outline-none transition-opacity group-hover/photo:opacity-100 hover:bg-neutral-950/90 focus-visible:opacity-100 focus-visible:ring-3 focus-visible:ring-ring/50 [@media(hover:none)]:opacity-100 [&_svg]:size-5",
        side === "left" ? "left-2" : "right-2",
      )}
    >
      {side === "left" ? <ChevronLeftIcon /> : <ChevronRightIcon />}
    </button>
  );
}

/** Whether to draw the outlines, kept in localStorage when it can be, so every photo agrees. */
function useOutlines(): [boolean, (show: boolean) => void] {
  const show = useSyncExternalStore(subscribeOutlines, readOutlines, () => true);
  return [show, writeOutlines];
}

const outlineListeners = new Set<() => void>();
// Used when storage is blocked: the toggle then lasts until the page reloads
let outlinesFallback = true;

function subscribeOutlines(listener: () => void) {
  outlineListeners.add(listener);
  return () => outlineListeners.delete(listener);
}

function readOutlines() {
  try {
    const stored = localStorage.getItem(OUTLINES_KEY);
    return stored === null ? outlinesFallback : stored !== "hidden";
  } catch {
    return outlinesFallback;
  }
}

function writeOutlines(show: boolean) {
  outlinesFallback = show;
  try {
    localStorage.setItem(OUTLINES_KEY, show ? "shown" : "hidden");
  } catch {}
  outlineListeners.forEach((listener) => listener());
}

/** Every region the analyses measured in the photo, such as each tomato, in its metric's colour. */
function measuredRegions(inspection: Inspection, analyses: AnalysisInfo[]) {
  return analyses.flatMap((analysis) =>
    (inspection.analyses[analysis.key]?.regions ?? []).map((region) => ({
      outline: region.outline,
      colour: metricColour(
        analysis.key,
        region.metric,
        analysis.metrics.findIndex((metric) => metric.key === region.metric),
      ),
    })),
  );
}

/** What the outlines' colours mean, with how many of each there are, in the analyses' order. */
function regionLegend(inspection: Inspection, analyses: AnalysisInfo[]) {
  return analyses.flatMap((analysis) => {
    const regions = inspection.analyses[analysis.key]?.regions ?? [];
    return analysis.metrics.flatMap((metric, position) => {
      const count = regions.filter((region) => region.metric === metric.key).length;
      if (count === 0) return [];
      const colour = metricColour(analysis.key, metric.key, position);
      return [{ key: `${analysis.key}.${metric.key}`, label: metric.label, colour, count }];
    });
  });
}
