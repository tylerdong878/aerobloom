import { PlusIcon, QrCodeIcon, SproutIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { BedSnapshot } from "@/lib/client";
import { cn } from "@/lib/utils";

import { bedStatus, STATUS, statusLook } from "./status";

// The backend places beds three to a row (GRID_COLUMNS in routers/garden.py).
const COLUMNS = 3;
const MAX_SPROUTS = 5;

export function GardenMap({
  beds,
  error,
  selectedId,
  onSelect,
  onAdd,
  drone,
}: {
  beds: BedSnapshot[] | undefined;
  error: string | null;
  selectedId: number | null;
  onSelect: (id: number) => void;
  onAdd: () => void;
  // Where the drone is: on the pad, or out inspecting a bed
  drone: string | null;
}) {
  // The "Add bed" tile sits where the backend will put the next bed: the first free cell.
  const taken = new Set(beds?.map((bed) => bed.row * COLUMNS + bed.col));
  let slot = 0;
  while (taken.has(slot)) slot++;
  const addRow = Math.floor(slot / COLUMNS);
  const addCol = slot % COLUMNS;

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle>Garden map</CardTitle>
        <CardAction className="flex items-center gap-3 text-xs text-muted-foreground">
          {(["healthy", "watch", "needs_water"] as const).map((status) => (
            <span key={status} className="hidden items-center gap-1.5 sm:flex">
              <span className={cn("size-2 rounded-full", STATUS[status].dot)} />
              {STATUS[status].label}
            </span>
          ))}
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col">
        <div className="flex flex-1 flex-col gap-3 rounded-lg border bg-muted/40 bg-[linear-gradient(to_right,var(--input)_1px,transparent_1px),linear-gradient(to_bottom,var(--input)_1px,transparent_1px)] bg-[size:24px_24px] p-3 sm:p-4">
          {beds === undefined ? (
            error ? (
              <p className="m-auto max-w-xs text-center text-muted-foreground">{error}</p>
            ) : (
              <div className="grid grid-cols-3 gap-3">
                {Array.from({ length: 6 }, (_, index) => (
                  <Skeleton key={index} className="h-28 rounded-lg" />
                ))}
              </div>
            )
          ) : beds.length === 0 ? (
            <div className="m-auto flex max-w-xs flex-col items-center gap-3 py-10 text-center">
              <p className="font-medium">No beds yet</p>
              <p className="text-muted-foreground">
                Add the beds in your garden to see them on the map, with their photos and
                watering settings.
              </p>
              <Button onClick={onAdd}>
                <PlusIcon />
                Add bed
              </Button>
            </div>
          ) : (
            <div className="grid flex-1 auto-rows-fr grid-cols-3 gap-3">
              {beds.map((bed) => (
                <BedTile
                  key={bed.id}
                  bed={bed}
                  selected={bed.id === selectedId}
                  onSelect={() => onSelect(bed.id)}
                />
              ))}
              <button
                type="button"
                onClick={onAdd}
                className="flex min-h-24 flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-input text-muted-foreground transition-colors outline-none hover:bg-card hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50"
                style={{ gridRow: addRow + 1, gridColumn: addCol + 1 }}
              >
                <PlusIcon className="size-4" />
                Add bed
              </button>
            </div>
          )}

          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <span className="flex size-12 items-center justify-center rounded-lg border border-dashed border-input bg-card/60">
              <Quadcopter className={cn("size-9", drone === null && "opacity-40")} />
            </span>
            <span className="flex flex-col">
              Home pad
              <span>{drone ?? "Drone not connected"}</span>
            </span>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function BedTile({
  bed,
  selected,
  onSelect,
}: {
  bed: BedSnapshot;
  selected: boolean;
  onSelect: () => void;
}) {
  const look = statusLook(bedStatus(bed));
  const sprouts = Math.min(bed.plant_count, MAX_SPROUTS);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "flex min-h-24 min-w-0 flex-col justify-between gap-2 rounded-lg border bg-card p-2 text-left transition-shadow outline-none hover:ring-2 hover:ring-ring/40 focus-visible:ring-3 focus-visible:ring-ring/50 sm:p-3",
        selected && "ring-2 ring-primary hover:ring-primary",
      )}
      style={{ gridRow: bed.row + 1, gridColumn: bed.col + 1 }}
    >
      <span className="flex items-start justify-between gap-1">
        <span className={cn("mt-1 size-2 shrink-0 rounded-full", look.dot)} title={look.label} />
        {bed.waypoint && (
          <span className="flex min-w-0 items-center gap-1 text-[10px] text-muted-foreground">
            <span className="truncate">{bed.waypoint}</span>
            <QrCodeIcon className="size-4 shrink-0 text-foreground" />
          </span>
        )}
      </span>
      {bed.photo_url ? (
        <span className="relative min-h-12 flex-1 overflow-hidden rounded-md bg-muted">
          {/* eslint-disable-next-line @next/next/no-img-element -- served by FastAPI through the proxy */}
          <img
            src={bed.photo_url}
            alt={`Latest photo of bed ${bed.id}`}
            loading="lazy"
            className="absolute inset-0 size-full object-cover"
          />
        </span>
      ) : (
        <span className="flex justify-center gap-1 text-muted-foreground/60">
          {Array.from({ length: sprouts }, (_, index) => (
            <SproutIcon key={index} className="size-4 sm:size-5" />
          ))}
        </span>
      )}
      <span className="flex min-w-0 flex-col">
        <span className="truncate text-sm font-medium leading-tight">{bed.plant_name}</span>
        <span className="text-xs text-muted-foreground">Bed {bed.id}</span>
      </span>
    </button>
  );
}

function Quadcopter({ className }: { className?: string }) {
  const rotors = [
    [8, 8],
    [32, 8],
    [8, 32],
    [32, 32],
  ];
  return (
    <svg viewBox="0 0 40 40" className={className} aria-hidden>
      <path d="M8 8 L32 32 M32 8 L8 32" stroke="currentColor" strokeWidth={2} strokeLinecap="round" />
      {rotors.map(([x, y]) => (
        <circle
          key={`${x}-${y}`}
          cx={x}
          cy={y}
          r={6.5}
          fill="var(--card)"
          stroke="currentColor"
          strokeWidth={1.25}
        />
      ))}
      <rect x={14} y={14} width={12} height={12} rx={3} fill="currentColor" />
    </svg>
  );
}
