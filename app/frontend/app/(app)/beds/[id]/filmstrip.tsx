"use client";

import { ImageOffIcon, PauseIcon, PlayIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import type { Inspection } from "@/lib/client";
import { cn } from "@/lib/utils";

// How long each photo shows while playing, as a time-lapse
const FRAME_MS = 600;
// Where ← and → already mean something: typing, and controls that move between their own
// options with them, such as the time range or a chart's columns
const ARROW_KEY_OWNERS =
  "input, textarea, select, [contenteditable=true], [role=dialog], [role=group], [role=radiogroup], [role=listbox], [role=tablist], [role=menu], [role=menubar], [role=slider], [role=grid], [role=tree], [role=toolbar]";

/**
 * The bed's photos as a row of thumbnails under the photo they choose, oldest on the
 * left, with the month under the first photo of each. ← and → step through them, and ▶
 * plays them as a time-lapse, the charts following the photo shown.
 */
export function Filmstrip({
  photos,
  selectedId,
  onSelect,
  timeZone,
}: {
  // Oldest first
  photos: Inspection[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  timeZone: string;
}) {
  const strip = useRef<HTMLDivElement>(null);
  const selected = useRef<HTMLButtonElement>(null);
  const [playing, setPlaying] = useState(false);
  const index = Math.max(0, photos.findIndex((photo) => photo.id === selectedId));
  const month = new Intl.DateTimeFormat([], { month: "short", timeZone });
  const day = new Intl.DateTimeFormat([], { month: "short", day: "numeric", timeZone });

  function go(to: number) {
    const photo = photos[Math.min(photos.length - 1, Math.max(0, to))];
    if (photo) onSelect(photo.id);
  }

  function togglePlay() {
    // From the oldest when already at the newest, so ▶ always plays something
    if (!playing && index === photos.length - 1) go(0);
    setPlaying(!playing);
  }

  // Playing steps to the next photo, and stops at the newest
  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => {
      if (index >= photos.length - 1) setPlaying(false);
      else go(index + 1);
    }, FRAME_MS);
    return () => clearTimeout(timer);
  });

  // ← and → step through the photos, from the strip or anywhere they don't already mean
  // something else
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (target && !strip.current?.contains(target) && target.closest(ARROW_KEY_OWNERS)) return;
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      setPlaying(false);
      go(index + (event.key === "ArrowLeft" ? -1 : 1));
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // Keep the chosen photo in view, also when a longer range adds photos before it.
  // Scrolls only the strip: scrollIntoView would scroll the page to it as well.
  useEffect(() => {
    const row = strip.current;
    const photo = selected.current;
    if (!row || !photo) return;
    const left = photo.offsetLeft - row.offsetLeft;
    if (left < row.scrollLeft || left + photo.offsetWidth > row.scrollLeft + row.clientWidth) {
      row.scrollTo({ left: left - (row.clientWidth - photo.offsetWidth) / 2, behavior: playing ? "auto" : "smooth" });
    }
  }, [selectedId, playing, photos.length]);

  if (photos.length === 0) return null;
  return (
    <div className="flex items-start gap-2">
      <Button
        variant="outline"
        size="icon-sm"
        className="mt-2 shrink-0"
        disabled={photos.length < 2}
        onClick={togglePlay}
        aria-label={playing ? "Pause the time-lapse" : "Play the photos as a time-lapse"}
        title={playing ? "Pause" : "Play as a time-lapse"}
      >
        {playing ? <PauseIcon /> : <PlayIcon />}
      </Button>
      <div
        ref={strip}
        className="flex min-w-0 flex-1 gap-1 overflow-x-auto p-1 pb-0.5"
        role="listbox"
        aria-label="Photos of this bed, oldest first"
      >
        {photos.map((photo, position) => {
          const t = Date.parse(photo.ts);
          const isSelected = photo.id === selectedId;
          const newMonth = position === 0 || month.format(Date.parse(photos[position - 1].ts)) !== month.format(t);
          return (
            <button
              key={photo.id}
              ref={isSelected ? selected : undefined}
              type="button"
              role="option"
              aria-selected={isSelected}
              aria-label={day.format(t)}
              title={day.format(t)}
              onClick={() => {
                setPlaying(false);
                onSelect(photo.id);
              }}
              className="group flex w-14 shrink-0 flex-col gap-1 text-left outline-none"
            >
              <span
                className={cn(
                  "flex aspect-4/3 items-center justify-center overflow-hidden rounded-md bg-neutral-950 text-neutral-500 transition-opacity group-focus-visible:ring-3 group-focus-visible:ring-ring/50",
                  isSelected ? "ring-2 ring-foreground" : "opacity-60 group-hover:opacity-100",
                )}
              >
                {photo.image_url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- a signed Supabase URL
                  <img src={photo.image_url} alt="" className="size-full object-cover" loading="lazy" />
                ) : (
                  <ImageOffIcon className="size-3.5" />
                )}
              </span>
              <span className="h-4 text-xs text-muted-foreground">{newMonth ? month.format(t) : ""}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
