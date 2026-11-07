"use client";

import { useMemo } from "react";

import { DroneGlyph, PlantCluster } from "@/components/art";
import { Dot, Meter, Panel, Pill, StatusLegend } from "@/components/common";
import { gridSize, makeProjector } from "@/lib/garden";
import { useNow } from "@/lib/hooks";
import { droneLink, isMissionActive, useLive } from "@/lib/socket";
import { bedStatus, STATUS_LOOK } from "@/lib/status";
import type { BedSnapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

const HOME_POINT = { x: 4, y: 112 };

type Point = { x: number; y: number };

function smoothPath(points: Point[]) {
  if (points.length < 2) return "";
  let d = `M ${points[0].x} ${points[0].y}`;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[i - 1] ?? points[i];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[i + 2] ?? p2;
    d += ` C ${p1.x + (p2.x - p0.x) / 6} ${p1.y + (p2.y - p0.y) / 6}, ${p2.x - (p3.x - p1.x) / 6} ${p2.y - (p3.y - p1.y) / 6}, ${p2.x} ${p2.y}`;
  }
  return d;
}

export function GardenMap({
  beds,
  selectedId,
  onSelect,
}: {
  beds: BedSnapshot[];
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  const live = useLive();
  const now = useNow();
  const drone = droneLink(live, now);
  const { cols, rows } = gridSize(beds);
  const project = useMemo(() => makeProjector(beds), [beds]);
  const center = (b: BedSnapshot) => ({ x: ((b.col + 0.5) / cols) * 100, y: ((b.row + 0.5) / rows) * 100 });

  const mission = isMissionActive(live.mission) ? live.mission : null;
  const t = drone.online ? live.telemetry : null;
  const current = mission?.stops.find((s) => s.status === "current");
  const hoveringAt = mission && mission.hover_s !== null && current?.kind === "bed" ? current.bed_id : null;
  const docked = !t || (!t.flying && (!project || project(t.x_m, t.y_m).top > 100));
  const markerPos = t && project && !hoveringAt && !docked ? project(t.x_m, t.y_m) : null;

  const route = mission
    ? smoothPath([
        HOME_POINT,
        ...mission.stops.flatMap((s) => {
          const bed = s.kind === "bed" ? beds.find((b) => b.id === s.bed_id) : null;
          return bed ? [center(bed)] : [];
        }),
      ])
    : "";

  const where = !drone.online
    ? { tone: "offline" as const, text: "Drone offline" }
    : hoveringAt
      ? { tone: "watch" as const, text: `Drone at Bed ${hoveringAt}` }
      : mission && current?.kind === "bed"
        ? { tone: "watch" as const, text: `Flying to Bed ${current.bed_id}` }
        : mission
          ? { tone: "watch" as const, text: mission.status === "landing" ? "Drone landing" : "Returning home" }
          : docked
            ? { tone: "offline" as const, text: "Drone docked" }
            : { tone: "offline" as const, text: "Drone landed" };

  return (
    <Panel
      title="Garden map"
      className="flex-[999_1_640px]"
      action={
        <div className="flex flex-wrap items-center gap-3.5">
          <Pill tone={where.tone} className="px-3 py-1">
            {where.text}
          </Pill>
          <StatusLegend className="hidden sm:flex" />
        </div>
      }
    >
      <div className="bg-garden-grid relative rounded-xl p-3 sm:p-[18px]">
        <div className="relative">
          {route && (
            <svg
              viewBox="0 0 100 100"
              preserveAspectRatio="none"
              aria-hidden
              className="pointer-events-none absolute inset-0 hidden size-full overflow-visible sm:block"
            >
              <path
                d={route}
                fill="none"
                strokeWidth="1.6"
                strokeDasharray="6 6"
                vectorEffect="non-scaling-stroke"
                className="stroke-path"
              />
            </svg>
          )}
          <div
            className="relative grid grid-cols-2 gap-2.5 sm:grid-cols-[repeat(var(--cols),minmax(0,1fr))] sm:gap-4"
            style={{ "--cols": cols } as React.CSSProperties}
          >
            {beds.map((bed) => (
              <BedCard
                key={bed.id}
                bed={bed}
                selected={bed.id === selectedId}
                droneHere={hoveringAt === bed.id}
                onSelect={() => onSelect(bed.id)}
              />
            ))}
          </div>
          {markerPos && (
            <span
              className="pointer-events-none absolute z-10 hidden size-12 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-line-strong bg-surface/90 shadow-md transition-[left,top] sm:flex duration-500 ease-linear"
              style={{ left: `${markerPos.left}%`, top: `${markerPos.top}%` }}
            >
              <DroneGlyph className={cn("size-9", !t?.flying && "opacity-60")} title="Drone position" />
            </span>
          )}
        </div>
        <div className="relative mt-4 flex items-center gap-2.5 text-[13px] text-ink-muted">
          <span className="inline-flex size-11 items-center justify-center rounded-btn border border-dashed border-path bg-surface">
            {docked && drone.online ? (
              <DroneGlyph className="size-8" title="Drone on home pad" />
            ) : (
              <svg viewBox="0 0 24 24" fill="none" strokeWidth="1.8" aria-hidden className="size-5 stroke-ink-muted">
                <circle cx="12" cy="12" r="8" />
                <circle cx="12" cy="12" r="2.5" />
              </svg>
            )}
          </span>
          Home pad · charging dock
        </div>
      </div>
    </Panel>
  );
}

function BedCard({
  bed,
  selected,
  droneHere,
  onSelect,
}: {
  bed: BedSnapshot;
  selected: boolean;
  droneHere: boolean;
  onSelect: () => void;
}) {
  const status = bedStatus(bed);
  const look = status ? STATUS_LOOK[status] : null;
  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={`Bed ${bed.id}, ${bed.crop}, ${look?.label ?? "no data"}, soil moisture ${bed.moisture_pct ?? "unknown"} percent`}
      onClick={onSelect}
      className={cn(
        "relative flex min-h-[124px] flex-col justify-between gap-2.5 rounded-xl bg-surface text-left text-ink transition-[box-shadow,border-color] outline-none focus-visible:ring-3 focus-visible:ring-ring/40 sm:min-h-[150px]",
        selected
          ? "border-2 border-olive p-[11px] shadow-lg shadow-ink/10 sm:p-[13px]"
          : "border border-line p-3 hover:border-line-strong sm:p-3.5",
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="inline-flex min-w-0 items-center gap-2 text-[15px] font-bold">
          <Dot className={cn("size-[9px]", look?.dot ?? "bg-path")} />
          <span className="truncate">{bed.crop}</span>
        </span>
        <span className="shrink-0 text-xs text-ink-muted">Bed {bed.id}</span>
      </span>
      <span className="hidden sm:block">
        <PlantCluster status={status} count={Math.min(3, bed.plant_count)} />
      </span>
      <span className="flex flex-col gap-1.5">
        <span className="flex justify-between text-xs text-ink-muted">
          <span>Soil moisture</span>
          <span className="font-mono text-ink">{bed.moisture_pct === null ? "—" : `${bed.moisture_pct}%`}</span>
        </span>
        <Meter value={bed.moisture_pct ?? 0} barClassName={look?.bar} />
      </span>
      {droneHere && (
        <span className="absolute -top-4 -right-3 flex size-14 items-center justify-center rounded-full border border-line-strong bg-surface/90 shadow-sm">
          <DroneGlyph className="size-10" title="Drone position" />
        </span>
      )}
    </button>
  );
}
