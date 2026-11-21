"use client";

import { ImageOffIcon, SproutIcon } from "lucide-react";
import { useEffect, useRef } from "react";

import type { Inspection } from "@/lib/client";
import { cn } from "@/lib/utils";

/**
 * The bed's photos in a row, oldest on the left, newest on the right, each with its date
 * and plant count. Picking one shows it in the photo viewer above.
 */
export function PhotoTimeline({
  photos,
  selectedId,
  onSelect,
  day,
}: {
  // Oldest first
  photos: Inspection[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  day: (t: number) => string;
}) {
  const strip = useRef<HTMLDivElement>(null);
  const selected = useRef<HTMLButtonElement>(null);

  // Keep the chosen photo in view, starting at the newest on the right. Scrolls only the
  // strip: scrollIntoView would scroll the page down to it as well.
  useEffect(() => {
    const row = strip.current;
    const photo = selected.current;
    if (!row || !photo) return;
    const left = photo.offsetLeft;
    if (left < row.scrollLeft || left + photo.offsetWidth > row.scrollLeft + row.clientWidth) {
      row.scrollTo({ left: left - (row.clientWidth - photo.offsetWidth) / 2, behavior: "smooth" });
    }
  }, [selectedId]);
  useEffect(() => {
    strip.current?.scrollTo({ left: strip.current.scrollWidth });
  }, [photos.length]);

  return (
    <div ref={strip} className="relative flex gap-2 overflow-x-auto pb-2" role="listbox" aria-label="Photos of this bed, oldest first">
      {photos.map((photo) => {
        const isSelected = photo.id === selectedId;
        return (
          <button
            key={photo.id}
            ref={isSelected ? selected : undefined}
            type="button"
            role="option"
            aria-selected={isSelected}
            onClick={() => onSelect(photo.id)}
            className={cn(
              "flex w-28 shrink-0 flex-col gap-1 rounded-lg p-1 text-left text-xs outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              isSelected ? "bg-muted ring-2 ring-foreground" : "hover:bg-muted",
            )}
          >
            <span className="flex aspect-4/3 items-center justify-center overflow-hidden rounded-md bg-neutral-950 text-neutral-500">
              {photo.image_url ? (
                // eslint-disable-next-line @next/next/no-img-element -- a signed Supabase URL
                <img src={photo.image_url} alt="" className="size-full object-cover" loading="lazy" />
              ) : (
                <ImageOffIcon className="size-4" />
              )}
            </span>
            <span className="flex justify-between gap-1 px-0.5 tabular-nums">
              <span>{day(Date.parse(photo.ts))}</span>
              <span className="flex items-center gap-0.5 text-muted-foreground" title="Plants SAM 3 found">
                <SproutIcon className="size-3" />
                {photo.plant_count ?? photo.plants.length}
              </span>
            </span>
          </button>
        );
      })}
    </div>
  );
}
