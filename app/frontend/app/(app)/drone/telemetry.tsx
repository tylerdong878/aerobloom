"use client";

import { type ReactNode, useEffect, useState } from "react";

import { HOT_C, heading, horizontalSpeed, LOW_BATTERY_PCT, WARM_C } from "@/app/dashboard/drone-camera";
import { Badge } from "@/components/ui/badge";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { DroneStatus, DroneTelemetry } from "@/lib/client";
import { cn } from "@/lib/utils";

import {
  Airspeed,
  AttitudeIndicator,
  BubbleLevel,
  ClimbChevrons,
  Compass,
  FloorRadar,
  FrameBars,
  FuelGauge,
  GDisplay,
  HeightTape,
  Hourglass,
  LagScope,
  LinkSignal,
  Stopwatch,
  Thermometer,
} from "./gauges";

// The bridge sends the state once a second and stops when the drone goes quiet
export const STALE_MS = 5000;
// The downward sensor reads 10 cm with the motors off
const TOF_GROUND_CM = 10;
// A full Tello battery flies about 13 minutes; the rest is a rough guess from that
const FULL_FLIGHT_MIN = 13;
// Below this the camera looks choppy
const SMOOTH_FPS = 15;
// Past this the bubble level turns amber
const TILT_WARN_DEG = 25;
// The hourglass runs red below this
const LOW_MINUTES = 3;

type Level = "ok" | "warn" | "bad";

const LEVEL_TEXT: Record<Level, string> = {
  ok: "text-foreground",
  warn: "text-amber-600 dark:text-amber-400",
  bad: "text-red-600 dark:text-red-400",
};

/** Milliseconds since the drone last reported, updated every second; null before it has. */
export function useTelemetryAge(telemetry: DroneTelemetry | null) {
  const [now, setNow] = useState(0);
  useEffect(() => {
    const update = () => setNow(Date.now());
    const first = setTimeout(update, 0);
    const timer = setInterval(update, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, []);
  const at = telemetry?.received_at;
  if (!at || now === 0) return null;
  return Math.max(0, now - Date.parse(at));
}

function useStale(telemetry: DroneTelemetry | null) {
  const age = useTelemetryAge(telemetry);
  return { age, stale: age !== null && age > STALE_MS };
}

function LiveBadge({ age, stale }: { age: number | null; stale: boolean }) {
  return (
    <Badge
      variant="outline"
      className={cn("gap-1.5 tabular-nums", stale && "border-amber-500/60 text-amber-600 dark:text-amber-400")}
    >
      <span className={cn("size-1.5 rounded-full", stale ? "bg-amber-500" : "animate-pulse bg-emerald-500")} />
      {stale && age !== null ? `No update for ${Math.round(age / 1000)} s` : "Live"}
    </Badge>
  );
}

/** The instruments to glance at before and during a flight, beside the camera. */
export function FlightData({ drone }: { drone: DroneStatus }) {
  const telemetry = drone.telemetry;
  const { age, stale } = useStale(telemetry);
  const minutesLeft = telemetry === null ? 0 : Math.round((telemetry.battery_pct / 100) * FULL_FLIGHT_MIN);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Flight data</CardTitle>
        {telemetry && (
          <CardAction>
            <LiveBadge age={age} stale={stale} />
          </CardAction>
        )}
      </CardHeader>
      <CardContent>
        {telemetry === null ? (
          <p className="text-sm text-muted-foreground">Numbers show up once the drone connects.</p>
        ) : (
          <div className={cn("flex flex-col gap-3 transition-opacity", stale && "opacity-50")}>
            <div className="grid grid-cols-3 gap-2">
              <Instrument label="Attitude" value={tiltText(telemetry)}>
                <AttitudeIndicator pitch={telemetry.pitch_deg ?? 0} roll={telemetry.roll_deg ?? 0} />
              </Instrument>
              <Instrument
                label="Heading"
                value={telemetry.yaw_deg === null ? "–" : `${heading(telemetry.yaw_deg)}° ${compassPoint(heading(telemetry.yaw_deg))}`}
              >
                <Compass yaw={telemetry.yaw_deg} />
              </Instrument>
              <Instrument label="Temperature" value={tempText(telemetry)}>
                <Thermometer celsius={telemetry.temp_high_c} />
              </Instrument>
              <Instrument label="Battery" value={telemetry.battery_pct < LOW_BATTERY_PCT ? "Land now" : `${telemetry.battery_pct}%`}>
                <FuelGauge pct={telemetry.battery_pct} low={LOW_BATTERY_PCT} />
              </Instrument>
              <Instrument label="Time left" value={`About ${minutesLeft} min`}>
                <Hourglass minutes={minutesLeft} full={FULL_FLIGHT_MIN} low={LOW_MINUTES} />
              </Instrument>
              <Instrument label="Motors run" value={clock(telemetry.flight_time_s)}>
                <Stopwatch seconds={telemetry.flight_time_s} />
              </Instrument>
            </div>
            <TemperatureNote celsius={telemetry.temp_high_c} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/** Everything else the Tello and the video link report, across the page like a cockpit panel. */
export function InstrumentPanel({ drone }: { drone: DroneStatus }) {
  const telemetry = drone.telemetry;
  const { age, stale } = useStale(telemetry);
  if (telemetry === null) return null;
  const floor = telemetry.tof_cm === null || telemetry.tof_cm <= TOF_GROUND_CM ? null : telemetry.tof_cm;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Instrument panel</CardTitle>
        <CardAction>
          <LiveBadge age={age} stale={stale} />
        </CardAction>
      </CardHeader>
      <CardContent>
        <div className={cn("grid gap-5 transition-opacity xl:grid-cols-[2fr_1fr]", stale && "opacity-50")}>
          <Group title="Movement" className="sm:grid-cols-6">
            <Instrument label="Height" value={metres(telemetry.height_cm > 0 ? telemetry.height_cm : 0)}>
              <HeightTape metres={Math.max(0, telemetry.height_cm) / 100} />
            </Instrument>
            <Instrument label="Floor below" value={floor === null ? "–" : metres(floor)}>
              <FloorRadar metres={floor === null ? null : floor / 100} />
            </Instrument>
            <Instrument
              label="Vertical speed"
              value={telemetry.speed_z_ms === null ? "–" : `${telemetry.speed_z_ms.toFixed(1)} m/s`}
            >
              <ClimbChevrons ms={telemetry.speed_z_ms} />
            </Instrument>
            <Instrument label="Speed" value={speedText(telemetry)}>
              <Airspeed ms={horizontalSpeed(telemetry)} />
            </Instrument>
            <Instrument label="G-force" value={gForceText(telemetry)}>
              <GDisplay g={gForce(telemetry)} />
            </Instrument>
            <Instrument label="Tilt" value={tiltTotal(telemetry) === null ? "–" : `${tiltTotal(telemetry)}°`}>
              <BubbleLevel pitch={telemetry.pitch_deg} roll={telemetry.roll_deg} warnAt={TILT_WARN_DEG} />
            </Instrument>
          </Group>

          <Group title="Video">
            <Instrument label="Frame rate" value={drone.video_fps === null ? "–" : `${Math.round(drone.video_fps)} fps`}>
              <FrameBars fps={drone.video_fps} smooth={SMOOTH_FPS} />
            </Instrument>
            <Instrument label="Lag" value={lagText(drone.video_age_ms)}>
              <LagScope ms={drone.video_age_ms} />
            </Instrument>
            <Instrument label="Linked for" value={<LinkedFor since={drone.connected_at} />}>
              <LinkSignal bars={linkBars(drone.video_age_ms)} />
            </Instrument>
          </Group>
        </div>
      </CardContent>
    </Card>
  );
}

function Instrument({ label, value, children }: { label: string; value: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1 rounded-lg border bg-muted/30 p-2">
      {children}
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-sm font-medium tabular-nums">{value}</span>
    </div>
  );
}

function tempLevel(celsius: number): Level {
  return celsius >= HOT_C ? "bad" : celsius >= WARM_C ? "warn" : "ok";
}

function tempText(telemetry: DroneTelemetry) {
  const { temp_low_c: low, temp_high_c: high } = telemetry;
  if (high === null) return "–";
  return low === null || low === high ? `${high} °C` : `${low}–${high} °C`;
}

function TemperatureNote({ celsius }: { celsius: number | null }) {
  if (celsius === null) return null;
  const level = tempLevel(celsius);
  if (level === "ok") return null;
  return (
    <p className={cn("-mt-3 text-xs", LEVEL_TEXT[level])}>
      {level === "bad"
        ? "Too hot to take off. Power it off and let it cool for 10 minutes."
        : "Warming up on the ground. Take off soon or let it cool."}
    </p>
  );
}

function Group({ title, className, children }: { title: string; className?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h3>
      <div className={cn("grid grid-cols-3 gap-2", className)}>{children}</div>
    </section>
  );
}

/** How long the bridge has been connected, counting up. */
function LinkedFor({ since }: { since: string | null }) {
  const [now, setNow] = useState(0);
  useEffect(() => {
    const update = () => setNow(Date.now());
    const first = setTimeout(update, 0);
    const timer = setInterval(update, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, []);
  if (since === null || now === 0) return "–";
  const seconds = Math.max(0, Math.round((now - Date.parse(since)) / 1000));
  if (seconds < 3600) return clock(seconds);
  return `${Math.floor(seconds / 3600)} h ${Math.floor((seconds % 3600) / 60)} min`;
}

function gForce(telemetry: DroneTelemetry) {
  const { accel_x_g: x, accel_y_g: y, accel_z_g: z } = telemetry;
  if (x === null || y === null || z === null) return null;
  return Math.hypot(x, y, z);
}

function gForceText(telemetry: DroneTelemetry) {
  const g = gForce(telemetry);
  return g === null ? "–" : `${g.toFixed(2)} g`;
}

function tiltTotal(telemetry: DroneTelemetry) {
  if (telemetry.pitch_deg === null || telemetry.roll_deg === null) return null;
  return Math.round(Math.hypot(telemetry.pitch_deg, telemetry.roll_deg));
}

function metres(centimetres: number) {
  return centimetres === 0 ? "Ground" : `${(centimetres / 100).toFixed(2)} m`;
}

function lagText(ms: number | null) {
  if (ms === null) return "–";
  return ms < 1000 ? `${ms} ms` : `${Math.round(ms / 1000)} s`;
}

/** Four bars while frames arrive promptly, fewer as they lag. */
function linkBars(ms: number | null) {
  if (ms === null) return 0;
  return ms < 300 ? 4 : ms < 1000 ? 3 : ms < 5000 ? 2 : 1;
}

function tiltText(telemetry: DroneTelemetry) {
  if (telemetry.pitch_deg === null || telemetry.roll_deg === null) return "–";
  if (telemetry.pitch_deg === 0 && telemetry.roll_deg === 0) return "Level";
  return `${telemetry.pitch_deg}° / ${telemetry.roll_deg}°`;
}

function compassPoint(degrees: number) {
  return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(degrees / 45) % 8];
}

function speedText(telemetry: DroneTelemetry) {
  const across = horizontalSpeed(telemetry);
  return across === null ? "–" : `${across.toFixed(1)} m/s`;
}

function clock(seconds: number) {
  const minutes = Math.floor(seconds / 60);
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}
