"use client";

import { PencilIcon } from "lucide-react";
import { Area, AreaChart, ReferenceLine, XAxis, YAxis } from "recharts";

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
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { Separator } from "@/components/ui/separator";
import type { Reading } from "@/lib/client";
import type { BedSnapshot, Inspection } from "@/lib/types";
import type { LatestReading } from "@/lib/use-latest-reading";
import { cn } from "@/lib/utils";

import {
  ago,
  airReadingValid,
  bedStatus,
  sensorStatus,
  STATUS,
  STRESS_ALERT,
  statusLook,
} from "./status";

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

const chartConfig = {
  stress: { label: "Stress", color: "var(--foreground)" },
} satisfies ChartConfig;

export function PlantPanel({
  bed,
  history,
  sensors,
  now,
  onEdit,
}: {
  bed: BedSnapshot;
  // The last 30 days of inspections, oldest first
  history: Inspection[] | undefined;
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
          {bed.crop}{" "}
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
        </CardAction>
      </CardHeader>

      <CardContent className="flex flex-col gap-4">
        <StressTrend bed={bed} history={history} now={now} />

        <Separator />

        <div className="flex items-baseline justify-between gap-2">
          <span className="text-muted-foreground">Soil moisture and nutrients</span>
          <span className="text-xs text-muted-foreground">Soil probe not connected</span>
        </div>

        <Separator />

        <AirAndLight sensors={sensors} />
      </CardContent>
    </Card>
  );
}

function StressTrend({
  bed,
  history,
  now,
}: {
  bed: BedSnapshot;
  history: Inspection[] | undefined;
  now: number;
}) {
  const data = (history ?? []).map((inspection) => ({
    day: new Date(inspection.ts).toLocaleDateString([], { month: "short", day: "numeric" }),
    stress: inspection.stress,
  }));
  const high = bed.stress !== null && bed.stress >= STRESS_ALERT;

  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-baseline justify-between">
        <span className="text-muted-foreground">
          Plant stress
          {bed.inspected_at && now > 0 && (
            <span className="text-xs"> · inspected {ago(bed.inspected_at, now)}</span>
          )}
        </span>
        <span
          className={cn(
            "text-2xl font-semibold tabular-nums",
            high && STATUS.needs_water.text,
          )}
        >
          {bed.stress !== null ? bed.stress.toFixed(2) : "–"}
        </span>
      </div>
      {data.length >= 2 ? (
        <ChartContainer config={chartConfig} className="aspect-auto h-32 w-full">
          <AreaChart data={data} margin={{ top: 12, right: 4, bottom: 0, left: 4 }}>
            <XAxis dataKey="day" tickLine={false} axisLine={false} tickMargin={6} interval="preserveStartEnd" />
            <YAxis hide domain={[0, 1]} />
            <ReferenceLine
              y={STRESS_ALERT}
              stroke="var(--muted-foreground)"
              strokeDasharray="3 3"
              label={{
                value: "needs attention",
                position: "insideTopLeft",
                fill: "var(--muted-foreground)",
                fontSize: 10,
              }}
            />
            <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="line" />} />
            <Area
              dataKey="stress"
              type="monotone"
              stroke="var(--color-stress)"
              strokeWidth={2}
              fill="var(--color-stress)"
              fillOpacity={0.08}
              isAnimationActive={false}
            />
          </AreaChart>
        </ChartContainer>
      ) : (
        <p className="text-xs text-muted-foreground">
          {data.length === 0
            ? "No inspection photos in the last 30 days. Add one to score this bed."
            : "One inspection so far. The trend shows from the second photo."}
        </p>
      )}
    </div>
  );
}

// Garden-wide readings from the Caretaker's BME280 and AS7341, the same for every bed.
function AirAndLight({ sensors }: { sensors: LatestReading }) {
  const status = sensorStatus(sensors);
  const reading = sensors.latest?.reading;
  const air = reading && airReadingValid(reading) ? reading : undefined;
  const counts = SPECTRUM.map(([, key]) => (reading ? Number(reading[key]) : 0));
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
          value={reading ? reading.light_clear.toLocaleString() : "–"}
          hint={reading ? `clear · NIR ${reading.light_nir.toLocaleString()}` : undefined}
        />
      </dl>

      {reading && (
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
