"use client";

import { CloudRainIcon, SunIcon, ThermometerIcon } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Slider } from "@/components/ui/slider";
import type { Season, SimView, SimWeather } from "@/lib/types";
import { cn } from "@/lib/utils";

const SPEEDS = [
  { speed: 0, label: "Paused" },
  { speed: 1, label: "Real time" },
  { speed: 60, label: "1 h / min" },
  { speed: 1440, label: "1 day / min" },
  { speed: 8760, label: "1 year / h" },
];
const WEATHER: { value: SimWeather; label: string }[] = [
  { value: "normal", label: "Normal" },
  { value: "rainy", label: "Rainy" },
  { value: "drought", label: "Drought" },
  { value: "heatwave", label: "Heatwave" },
];
const SEASONS: Season[] = ["spring", "summer", "autumn", "winter"];
// The simulator reports every second; older than this, it has probably stopped.
const STALE_AFTER_MS = 10000;

const sliderValue = (value: number | readonly number[]) => (Array.isArray(value) ? value[0] : (value as number));

// The simulated garden (AEROBLOOM_SIM=1): its clock and weather from sim.caretaker, and
// the controls it follows.
export function SimPanel({
  sim,
  now,
  onChange,
}: {
  sim: SimView;
  now: number;
  onChange: (patch: { speed?: number; weather?: SimWeather; temp_offset_c?: number; jump_to?: Season }) => void;
}) {
  const { controls, state } = sim;
  const running = state !== null && sim.reported_at !== null && now - new Date(sim.reported_at).getTime() < STALE_AFTER_MS;
  const [offset, setOffset] = useState<number | null>(null);
  const shownOffset = offset ?? controls.temp_offset_c;

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Simulated garden</CardTitle>
        <CardDescription>
          {state ? (
            <>
              {new Date(state.sim_time).toLocaleString([], {
                weekday: "short",
                month: "short",
                day: "numeric",
                hour: "2-digit",
                minute: "2-digit",
                hour12: false,
              })}{" "}
              · <span className="capitalize">{state.season}</span>
            </>
          ) : (
            "Weather, soil and pumps for the sim beds"
          )}
        </CardDescription>
        <CardAction>
          <Badge variant="outline" className="gap-1.5 text-muted-foreground">
            <span className={cn("size-2 rounded-full", running ? "bg-emerald-500" : "bg-muted-foreground/40")} />
            {running ? (controls.speed === 0 ? "Paused" : "Running") : "Simulator not running"}
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {!running && (
          <p className="text-sm text-muted-foreground">
            Start it with <code className="text-foreground">ros2 launch aerobloom_sim sim.launch.py</code>, or on its own
            with <code className="text-foreground">python3 -m sim.caretaker</code> in <code>sim/src</code>.
          </p>
        )}
        {state && (
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
            <Stat icon={<ThermometerIcon className="size-4" />} label="Air" value={`${state.air_temp_c.toFixed(1)} °C`} />
            <Stat label="Humidity" value={`${state.humidity_pct.toFixed(0)}%`} />
            <Stat icon={<SunIcon className="size-4" />} label="Sun" value={state.light_lux > 0 ? `${(state.light_lux / 1000).toFixed(0)} klx` : "Night"} />
            <Stat
              icon={<CloudRainIcon className="size-4" />}
              label="Rain"
              value={state.raining ? `Raining · ${state.rain_today_mm} mm` : `${state.rain_today_mm} mm today`}
            />
          </dl>
        )}

        <div className="grid gap-x-8 gap-y-3 lg:grid-cols-2">
          <Row label="Time">
            {SPEEDS.map(({ speed, label }) => (
              <Button
                key={speed}
                size="sm"
                variant={controls.speed === speed ? "default" : "outline"}
                onClick={() => onChange({ speed })}
              >
                {label}
              </Button>
            ))}
          </Row>
          <Row label="Jump to">
            {SEASONS.map((season) => (
              <Button key={season} size="sm" variant="outline" className="capitalize" onClick={() => onChange({ jump_to: season })}>
                {season}
              </Button>
            ))}
          </Row>
          <Row label="Weather">
            {WEATHER.map(({ value, label }) => (
              <Button
                key={value}
                size="sm"
                variant={controls.weather === value ? "default" : "outline"}
                onClick={() => onChange({ weather: value })}
              >
                {label}
              </Button>
            ))}
          </Row>
          <Row label="Temperature">
            <Slider
              className="max-w-56"
              value={[shownOffset]}
              min={-10}
              max={10}
              step={1}
              onValueChange={(next) => setOffset(sliderValue(next))}
              onValueCommitted={(next) => {
                setOffset(null);
                onChange({ temp_offset_c: sliderValue(next) });
              }}
              aria-label="Temperature offset"
            />
            <span className="w-14 text-sm text-foreground tabular-nums">
              {shownOffset > 0 ? "+" : ""}
              {shownOffset} °C
            </span>
          </Row>
        </div>
      </CardContent>
    </Card>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="w-24 shrink-0 text-xs text-muted-foreground">{label}</span>
      {children}
    </div>
  );
}

function Stat({ icon, label, value }: { icon?: React.ReactNode; label: string; value: string }) {
  return (
    <div className="flex flex-col">
      <dt className="flex items-center gap-1 text-xs text-muted-foreground">
        {icon}
        {label}
      </dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}
