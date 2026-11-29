"use client";

import { ArrowUpRightIcon, PencilIcon } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import type { Reading } from "@/lib/client";
import type { BedSnapshot } from "@/lib/client";
import type { LatestReading } from "@/lib/use-latest-reading";
import { cn } from "@/lib/utils";

import { ago, airReadingValid, bedStatus, sensorStatus, STATUS, statusLook } from "./status";

// AS7341 visible channels, coloured roughly as the eye sees each wavelength.
const SPECTRUM: [nm: number, key: keyof Reading, colour: string][] = [
  [415, "light_415nm", "#7c3aed"],
  [445, "light_445nm", "#4f46e5"],
  [480, "light_480nm", "#0ea5e9"],
  [515, "light_515nm", "#10b981"],
  [555, "light_555nm", "#84cc16"],
  [590, "light_590nm", "#eab308"],
  [630, "light_630nm", "#f97316"],
  [680, "light_680nm", "#dc2626"],
];

export function PlantPanel({
  bed,
  sensors,
  now,
  onEdit,
}: {
  bed: BedSnapshot;
  sensors: LatestReading;
  now: number;
  onEdit: () => void;
}) {
  const look = statusLook(bedStatus(bed));
  const details = [
    `${bed.plant_count} ${bed.plant_count === 1 ? "plant" : "plants"}`,
    bed.planted_on && `planted ${new Date(`${bed.planted_on}T00:00`).toLocaleDateString([], { month: "short", day: "numeric" })}`,
    bed.waypoint && `waypoint ${bed.waypoint}`,
  ].filter(Boolean);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-lg">
          {bed.plant_name}{" "}
          <span className="text-sm font-normal text-muted-foreground">Bed {bed.id}</span>
        </CardTitle>
        <CardDescription>{details.join(" · ")}</CardDescription>
        <CardAction className="flex items-center gap-1">
          <Badge variant="outline" className="gap-1.5">
            <span className={cn("size-2 rounded-full", look.dot)} />
            {look.label}
          </Badge>
          <Button variant="ghost" size="icon-sm" onClick={onEdit} aria-label={`Edit bed ${bed.id}`}>
            <PencilIcon />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            render={<Link href={`/beds/${bed.id}`} />}
            nativeButton={false}
            aria-label={`Bed ${bed.id}'s history`}
            title="History: photos, plant count and moisture"
          >
            <ArrowUpRightIcon />
          </Button>
        </CardAction>
      </CardHeader>

      <CardContent className="flex flex-col gap-4">
        <div className="flex items-baseline justify-between gap-2">
          <span className="text-muted-foreground">Last inspection</span>
          <span className="text-xs text-muted-foreground">
            {bed.inspected_at ? (now > 0 ? ago(bed.inspected_at, now) : "") : "No photos yet"}
          </span>
        </div>

        <Separator />

        <Soil bed={bed} />

        <Separator />

        <AirAndLight sensors={sensors} />
      </CardContent>
    </Card>
  );
}

// The bed's own Caretaker: its soil probe against the bed's watering threshold.
function Soil({ bed }: { bed: BedSnapshot }) {
  const moisture = bed.moisture_pct;
  if (moisture === null) {
    return (
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-muted-foreground">Soil moisture</span>
        <span className="text-xs text-muted-foreground">
          {bed.device_id ? `Waiting for ${bed.device_id}` : "No Caretaker in this bed"}
        </span>
      </div>
    );
  }
  const look = statusLook(bedStatus(bed));
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-muted-foreground">Soil moisture</span>
        <span className="text-xs text-muted-foreground">
          {bed.auto_water ? `Waters itself below ${bed.threshold_pct}%` : `Needs water below ${bed.threshold_pct}%`}
        </span>
      </div>
      <div className="flex items-center gap-3">
        <span className={cn("text-2xl font-semibold tabular-nums", look.text)}>{moisture.toFixed(0)}%</span>
        <div className="relative h-2 flex-1 overflow-hidden rounded-full bg-muted">
          <div className={cn("h-full rounded-full", look.dot)} style={{ width: `${Math.min(100, moisture / 0.6)}%` }} />
          {/* The threshold, on the same 0-60 % scale as the bar */}
          <div className="absolute inset-y-0 w-px bg-foreground/60" style={{ left: `${bed.threshold_pct / 0.6}%` }} />
        </div>
      </div>
    </div>
  );
}

// Garden-wide readings from the Caretaker's BME280 and AS7341, the same for every bed.
function AirAndLight({ sensors }: { sensors: LatestReading }) {
  const status = sensorStatus(sensors);
  const reading = sensors.latest?.reading;
  const air = reading && airReadingValid(reading) ? reading : undefined;
  // The AS7341's values, if this Caretaker has one
  const light = reading?.light_clear != null ? reading : undefined;
  const counts = SPECTRUM.map(([, key]) => (light ? Number(light[key] ?? 0) : 0));
  const max = Math.max(1, ...counts);

  return (
    <div className={cn("flex flex-col gap-3", (sensors.stale || sensors.error) && "opacity-60")}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-muted-foreground">Air and light</span>
        <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <span className={cn("size-2 rounded-full", status.dot)} />
          {status.label}
        </span>
      </div>

      <dl className="grid grid-cols-3 gap-x-4 gap-y-3">
        <Stat
          label="Air temp"
          value={air ? `${air.air_temperature_c.toFixed(1)} °C` : "–"}
          hint={air ? `${air.air_pressure_hpa.toFixed(0)} hPa` : reading ? "Check sensor" : undefined}
          warn={reading && !air}
        />
        <Stat label="Humidity" value={air ? `${air.air_humidity_percent.toFixed(0)}%` : "–"} />
        <Stat
          label="Light"
          value={light?.light_clear != null ? light.light_clear.toLocaleString() : "–"}
          hint={light ? `clear · NIR ${light.light_nir?.toLocaleString() ?? "–"}` : undefined}
        />
      </dl>

      {light && (
        <div className="flex flex-col gap-1">
          <div className="flex h-8 items-end gap-1" aria-label="Light spectrum, raw sensor counts">
            {SPECTRUM.map(([nm, , colour], index) => (
              <div
                key={nm}
                className="flex-1 rounded-sm"
                style={{
                  height: `${Math.max(4, (counts[index] / max) * 100)}%`,
                  backgroundColor: colour,
                }}
                title={`${nm} nm: ${counts[index]}`}
              />
            ))}
          </div>
          <div className="flex justify-between text-[10px] text-muted-foreground tabular-nums">
            <span>415 nm</span>
            <span>raw counts</span>
            <span>680 nm</span>
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({
  label,
  value,
  hint,
  warn,
}: {
  label: string;
  value: string;
  hint?: string;
  warn?: boolean;
}) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={cn("font-medium tabular-nums", warn && STATUS.watch.text)}>
        {value}
        {hint && <span className="block text-[11px] font-normal text-muted-foreground">{hint}</span>}
      </dd>
    </div>
  );
}
