"use client";

import { PlusIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { bedStatus, statusLook } from "@/app/dashboard/status";
import { Button } from "@/components/ui/button";
import type { BedSnapshot } from "@/lib/client";
import { cn } from "@/lib/utils";

/**
 * Every bed in the garden as a tab, with its status and number, the one showing picked
 * out: which bed this is, and the others a click away. A garden with many plots scrolls
 * sideways, keeping the current one in view.
 */
export function BedTabs({
  current,
  beds,
  range,
  onAdd,
}: {
  current: number;
  beds: BedSnapshot[];
  range: string;
  onAdd: () => void;
}) {
  const strip = useRef<HTMLDivElement>(null);
  const selected = useRef<HTMLAnchorElement>(null);

  // Also once the full list replaces the first render's lone tab. Scrolls only the strip:
  // scrollIntoView would scroll the page as well
  useEffect(() => {
    const row = strip.current;
    const tab = selected.current;
    if (!row || !tab) return;
    const left = tab.offsetLeft - row.offsetLeft;
    if (left < row.scrollLeft || left + tab.offsetWidth > row.scrollLeft + row.clientWidth) {
      row.scrollTo({ left: left - (row.clientWidth - tab.offsetWidth) / 2 });
    }
  }, [current, beds.length]);

  return (
    <div className="flex min-w-0 items-center gap-2">
      <nav
        ref={strip}
        aria-label="Beds"
        className="flex min-w-0 gap-1 overflow-x-auto rounded-lg bg-muted p-1"
      >
        {beds.map((bed) => {
          const isCurrent = bed.id === current;
          const look = statusLook(bedStatus(bed));
          return (
            <Link
              key={bed.id}
              ref={isCurrent ? selected : undefined}
              href={`/beds/${bed.id}?range=${range}`}
              aria-current={isCurrent ? "page" : undefined}
              className={cn(
                "flex shrink-0 items-center gap-2 rounded-md px-3 py-1.5 text-sm whitespace-nowrap outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                isCurrent
                  ? "bg-background font-medium text-foreground shadow-sm"
                  : "text-muted-foreground hover:bg-background/50 hover:text-foreground",
              )}
            >
              <span className={cn("size-2 shrink-0 rounded-full", look.dot)} title={look.label} />
              {bed.plant_name}
              <span className="font-mono text-xs text-muted-foreground tabular-nums">{bed.id}</span>
            </Link>
          );
        })}
      </nav>
      <Button variant="ghost" size="icon-sm" onClick={onAdd} aria-label="Add bed" title="Add bed">
        <PlusIcon />
      </Button>
    </div>
  );
}
