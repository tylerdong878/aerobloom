"use client";

import { ChevronLeftIcon, ChevronRightIcon, ImageOffIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import type { Inspection } from "@/lib/types";
import { cn } from "@/lib/utils";

import { ago, STRESS_ALERT, STRESS_WATCH } from "./status";

// The drone has no video link yet, so this card shows the bed's inspection photos instead.
export function InspectionPhoto({
  inspections,
  uploading,
  error,
  now,
  onDelete,
}: {
  // Newest first
  inspections: Inspection[] | undefined;
  uploading: boolean;
  error: string | null;
  now: number;
  onDelete: (id: number) => Promise<void>;
}) {
  const [index, setIndex] = useState(0);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const count = inspections?.length ?? 0;
  const shown = inspections?.[Math.min(index, count - 1)];

  function step(by: number) {
    setIndex((current) => Math.min(count - 1, Math.max(0, current + by)));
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
    <Card>
      <CardHeader>
        <CardTitle>Inspection photo</CardTitle>
        <CardAction>
          <Badge variant="outline" className="gap-1.5 text-muted-foreground">
            <span className="size-2 rounded-full bg-muted-foreground/40" />
            Drone camera not connected
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="relative aspect-video overflow-hidden rounded-lg bg-neutral-950 text-neutral-300">
          {shown?.image_url && shown.width && shown.height ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element -- served by FastAPI through the proxy */}
              <img
                src={shown.image_url}
                alt={`Bed ${shown.bed_id}, ${shown.source ?? "inspection photo"}`}
                className="size-full object-contain"
              />
              <svg
                className="pointer-events-none absolute inset-0 size-full"
                viewBox={`0 0 ${shown.width} ${shown.height}`}
                preserveAspectRatio="xMidYMid meet"
                aria-hidden
              >
                {shown.plants.map((plant, plantIndex) => (
                  <path
                    key={plantIndex}
                    d={outlinePath(plant.outline)}
                    fill={stressColour(plant.stress)}
                    fillOpacity={0.25}
                    stroke={stressColour(plant.stress)}
                    strokeWidth={2}
                    vectorEffect="non-scaling-stroke"
                  />
                ))}
              </svg>
              <span className="absolute top-2 left-3 rounded-sm bg-neutral-950/70 px-1.5 font-mono text-[11px]">
                {shown.plant_count ?? shown.plants.length} plants · stress {shown.stress.toFixed(2)}
              </span>
            </>
          ) : (
            <div className="flex size-full flex-col items-center justify-center gap-2 px-6 text-center text-sm text-neutral-400">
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
                    : "No photos of this bed yet."}
              </p>
              {!uploading && inspections !== undefined && (
                <p className="text-xs text-neutral-500">
                  Add one from a phone or laptop. SAM 3 outlines each plant and scores its stress.
                </p>
              )}
            </div>
          )}
          {uploading && shown && (
            <span className="absolute inset-x-0 bottom-0 flex items-center gap-2 bg-neutral-950/80 px-3 py-1.5 text-xs">
              <Spinner className="size-3" />
              Finding plants in the new photo…
            </span>
          )}
        </div>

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
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    onClick={() => setConfirming(true)}
                    aria-label="Delete this photo"
                  >
                    <Trash2Icon />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    disabled={index === 0}
                    onClick={() => step(-1)}
                    aria-label="Newer photo"
                  >
                    <ChevronLeftIcon />
                  </Button>
                  <span className={cn("tabular-nums", count < 2 && "hidden")}>
                    {Math.min(index, count - 1) + 1} of {count}
                  </span>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    disabled={index >= count - 1}
                    onClick={() => step(1)}
                    aria-label="Older photo"
                  >
                    <ChevronRightIcon />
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

function stressColour(stress: number) {
  if (stress >= STRESS_ALERT) return "#ef4444";
  if (stress >= STRESS_WATCH) return "#f59e0b";
  return "#10b981";
}

/** One SVG path holding every polygon of a plant's outline. */
function outlinePath(outline: [number, number][][]) {
  return outline
    .map((polygon) => `M${polygon.map(([x, y]) => `${x},${y}`).join("L")}Z`)
    .join("");
}
