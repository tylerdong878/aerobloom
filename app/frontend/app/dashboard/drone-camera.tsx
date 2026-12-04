"use client";

import { CameraIcon, Loader2Icon, PlaneTakeoffIcon, RotateCwIcon, SquareIcon, VideoOffIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useSession } from "@/components/session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardAction,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import type { DroneMission, DroneStatus, DroneTelemetry } from "@/lib/client";
import { cn } from "@/lib/utils";

// MJPEG from FastAPI through the proxy: an <img> plays it with no script. It can't send
// headers, so the sign-in goes in the URL.
const STREAM_URL = "/api/drone/stream";
// The flight script warns at this level too.
export const LOW_BATTERY_PCT = 20;
// Around 90 °C the Tello refuses to take off, and it shuts down if it keeps heating.
// It heats up fast sitting on the ground with the video on.
export const WARM_C = 75;
export const HOT_C = 85;

// The drone inspector's states (drone/ros2_ws aerobloom_navigation/inspector.py)
export const STEPS: Record<string, string> = {
  REQUESTED: "Sending the drone",
  STARTING: "Starting",
  TAKEOFF: "Taking off",
  NAVIGATE: "Flying to the bed",
  VERIFY_TAG: "Looking for the bed's tag",
  ALIGN: "Lining up",
  RECORD_START: "Starting the video",
  PATTERN: "Taking photos",
  RECORD_STOP: "Saving the video",
  RETURN_TO_DOCK: "Flying home",
  LAND: "Landing",
  DELIVER: "Landed",
};

// The live view from the garden's drone bridge (see app/backend/routers/drone.py), with a
// placeholder in its place while the bridge isn't streaming, so the card keeps its size.
export function DroneCamera({
  drone,
  bedId,
  busy,
  onPhoto,
  onFly,
  onStop,
  flightError,
}: {
  // As useDrone gives it: undefined until the first answer, null while the backend can't be reached
  drone: DroneStatus | null | undefined;
  // The bed a photo or a flight from here inspects
  bedId: number | null;
  busy: boolean;
  onPhoto: () => void;
  onFly: () => void;
  onStop: () => void;
  // Why the last flight couldn't start or stop, if it couldn't
  flightError: string | null;
}) {
  const connected = drone?.connected ?? false;
  const telemetry = connected ? (drone?.telemetry ?? null) : null;
  const mission = drone?.mission ?? null;
  const tour = drone?.tour ?? null;
  const flying = (mission?.active ?? false) || tour !== null;
  const { session, garden } = useSession();
  const stream = new URLSearchParams({ access_token: session.access_token, garden_id: String(garden.id) });

  return (
    <Card>
      <CardHeader>
        <CardTitle>Drone camera</CardTitle>
        <CardAction>
          <Badge variant="outline" className="gap-1.5 text-muted-foreground">
            <span
              className={cn(
                "size-2 rounded-full",
                !connected
                  ? "bg-muted-foreground/40"
                  : telemetry && telemetry.battery_pct < LOW_BATTERY_PCT
                    ? "bg-amber-500"
                    : "bg-emerald-500",
              )}
            />
            {!connected ? "Offline" : drone?.sim ? "Simulated" : "Live"}
            {telemetry && ` · ${telemetry.battery_pct}%`}
          </Badge>
        </CardAction>
      </CardHeader>
      {/* A container, so the buttons sit side by side only where the card is wide enough */}
      <CardContent className="@container flex flex-col gap-3">
        <div className="relative aspect-[4/3] overflow-hidden rounded-lg bg-neutral-950">
          {/* A new key when the bridge reconnects: the old stream has ended, and the
              img would otherwise keep showing its last frame. */}
          {connected ? (
            <LiveStream key={drone?.connected_at} src={`${STREAM_URL}?${stream}`} />
          ) : (
            <div className="flex size-full flex-col items-center justify-center gap-2 px-6 text-center text-sm text-neutral-400">
              <VideoOffIcon className="size-5" />
              <p>
                {drone === undefined
                  ? "Checking the drone…"
                  : drone === null
                    ? "Can't reach the drone"
                    : "Drone not connected"}
              </p>
              {drone && (
                <p className="text-xs text-neutral-500">The view starts when the drone bridge connects.</p>
              )}
            </div>
          )}
          {telemetry && <Hud telemetry={telemetry} />}
        </div>

        {mission && <Mission mission={mission} tour={tour} />}
        {flightError && <p className="text-sm text-destructive">{flightError}</p>}

        {flying ? (
          <Button variant="outline" onClick={onStop}>
            <SquareIcon />
            {tour ? "Stop the flight and the rest of the tour" : "Stop the flight"}
          </Button>
        ) : (
          <div className="grid gap-2 @md:grid-cols-2">
            <Button disabled={!connected || bedId === null || busy} onClick={onFly}>
              <PlaneTakeoffIcon />
              {bedId !== null ? `Fly to Bed ${bedId} and inspect` : "Add a bed first"}
            </Button>
            <Button variant="outline" disabled={!connected || bedId === null || busy} onClick={onPhoto}>
              <CameraIcon />
              {busy ? "Finding plants…" : bedId !== null ? `Photo of Bed ${bedId} from here` : "Add a bed first"}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// Between attempts to reopen the stream after it fails or ends, such as when the Tello
// restarts its video. Otherwise the view stays black until the page is reloaded.
const STREAM_RETRY_MS = 2000;

function LiveStream({ src }: { src: string }) {
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  // An MJPEG <img> has no reliable load event; it has a size once a frame has shown
  const image = useRef<HTMLImageElement>(null);
  const [showing, setShowing] = useState(false);
  useEffect(() => {
    const timer = setInterval(() => setShowing((image.current?.naturalWidth ?? 0) > 0), 1000);
    return () => clearInterval(timer);
  }, [attempt]);
  useEffect(() => {
    if (!failed) return;
    const timer = setTimeout(() => {
      setFailed(false);
      setAttempt((current) => current + 1);
    }, STREAM_RETRY_MS);
    return () => clearTimeout(timer);
  }, [failed]);

  return (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element -- a live stream, not an image to optimise */}
      <img
        key={attempt}
        ref={image}
        src={`${src}&attempt=${attempt}`}
        alt="Live view from the drone"
        className="size-full object-contain"
        onError={() => setFailed(true)}
      />
      {(failed || !showing) && (
        <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm text-neutral-400">
          <Loader2Icon className="size-4 animate-spin" />
          {failed ? "Reconnecting the video…" : "Waiting for video from the drone…"}
        </div>
      )}
      <button
        type="button"
        onClick={() => setAttempt((current) => current + 1)}
        className="absolute right-2 bottom-2 rounded-sm bg-neutral-950/70 p-1 text-neutral-300 hover:text-white"
        title="Reload the video"
        aria-label="Reload the video"
      >
        <RotateCwIcon className="size-3.5" />
      </button>
    </>
  );
}

/** Live numbers over the picture, like a flight display. */
function Hud({ telemetry }: { telemetry: DroneTelemetry }) {
  const tag = "rounded-sm bg-neutral-950/70 px-1.5 py-0.5 font-mono text-[11px] text-neutral-200 tabular-nums";
  const speed = horizontalSpeed(telemetry);
  return (
    <>
      <div className="absolute top-2 left-2 flex flex-col items-start gap-1">
        <span className={tag}>{telemetry.height_cm > 0 ? `ALT ${(telemetry.height_cm / 100).toFixed(1)} m` : "ON GROUND"}</span>
        {speed !== null && <span className={tag}>SPD {speed.toFixed(1)} m/s</span>}
      </div>
      <div className="absolute top-2 right-2 flex flex-col items-end gap-1">
        <span className={cn(tag, telemetry.battery_pct < LOW_BATTERY_PCT && "text-amber-300")}>
          BAT {telemetry.battery_pct}%
        </span>
        {telemetry.temp_high_c !== null && (
          <span className={cn(tag, telemetry.temp_high_c >= HOT_C && "text-red-300")}>
            {telemetry.temp_high_c} °C
          </span>
        )}
      </div>
      {telemetry.yaw_deg !== null && (
        <span className={cn(tag, "absolute bottom-2 left-2")}>HDG {heading(telemetry.yaw_deg)}°</span>
      )}
    </>
  );
}

// The Tello reports yaw as -180..180 from where it powered on; shown as 0..359
export function heading(yaw: number) {
  return ((Math.round(yaw) % 360) + 360) % 360;
}

export function horizontalSpeed(telemetry: DroneTelemetry) {
  if (telemetry.speed_x_ms === null || telemetry.speed_y_ms === null) return null;
  return Math.hypot(telemetry.speed_x_ms, telemetry.speed_y_ms);
}

/** The flight as it goes: the inspector's step and progress, then how it ended. */
export function Mission({ mission, tour }: { mission: DroneMission; tour: string | null }) {
  if (mission.active) {
    const percent = Math.round(mission.progress * 100);
    return (
      <div className="flex flex-col gap-1.5">
        {tour && <span className="text-xs text-muted-foreground">{tour}</span>}
        <Progress value={percent} aria-label={`Bed ${mission.bed_id} inspection`}>
          <span className="text-sm">
            Bed {mission.bed_id}: {STEPS[mission.state] ?? mission.state}
          </span>
          <span className="ml-auto text-sm text-muted-foreground tabular-nums">{percent}%</span>
        </Progress>
      </div>
    );
  }
  return mission.success ? (
    <p className="text-sm text-muted-foreground">
      Bed {mission.bed_id} inspected. The photos show up once the drone has sent them.
      {tour && ` Next in ${tour.toLowerCase()} shortly.`}
    </p>
  ) : (
    <p className="text-sm text-destructive">
      Bed {mission.bed_id}: the flight stopped. {mission.error}
    </p>
  );
}
