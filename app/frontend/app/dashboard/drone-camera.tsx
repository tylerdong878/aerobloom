"use client";

import { CameraIcon, PlaneTakeoffIcon, SquareIcon } from "lucide-react";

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
import type { DroneMission, DroneStatus } from "@/lib/client";
import { cn } from "@/lib/utils";

// MJPEG from FastAPI through the proxy: an <img> plays it with no script. It can't send
// headers, so the sign-in goes in the URL.
const STREAM_URL = "/api/drone/stream";
// The flight script warns at this level too.
const LOW_BATTERY_PCT = 20;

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

// Shown only while the garden's drone bridge is streaming (see app/backend/routers/drone.py).
export function DroneCamera({
  drone,
  bedId,
  busy,
  onPhoto,
  onFly,
  onStop,
  flightError,
}: {
  drone: DroneStatus;
  // The bed a photo or a flight from here inspects
  bedId: number | null;
  busy: boolean;
  onPhoto: () => void;
  onFly: () => void;
  onStop: () => void;
  // Why the last flight couldn't start or stop, if it couldn't
  flightError: string | null;
}) {
  const telemetry = drone.telemetry;
  const mission = drone.mission;
  const flying = (mission?.active ?? false) || drone.tour !== null;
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
                telemetry && telemetry.battery_pct < LOW_BATTERY_PCT ? "bg-amber-500" : "bg-emerald-500",
              )}
            />
            Live{telemetry && ` · ${telemetry.battery_pct}%`}
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="relative aspect-[4/3] overflow-hidden rounded-lg bg-neutral-950">
          {/* A new key when the bridge reconnects: the old stream has ended, and the
              img would otherwise keep showing its last frame. */}
          {/* eslint-disable-next-line @next/next/no-img-element -- a live stream, not an image to optimise */}
          <img
            key={drone.connected_at}
            src={`${STREAM_URL}?${stream}`}
            alt="Live view from the drone"
            className="size-full object-contain"
          />
          {telemetry && telemetry.height_cm > 0 && (
            <span className="absolute top-2 left-3 rounded-sm bg-neutral-950/70 px-1.5 font-mono text-[11px] text-neutral-300">
              {(telemetry.height_cm / 100).toFixed(1)} m up
            </span>
          )}
        </div>

        {mission && <Mission mission={mission} tour={drone.tour} />}
        {flightError && <p className="text-sm text-destructive">{flightError}</p>}

        {flying ? (
          <Button variant="outline" onClick={onStop}>
            <SquareIcon />
            {drone.tour ? "Stop the flight and the rest of the tour" : "Stop the flight"}
          </Button>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            <Button disabled={bedId === null || busy} onClick={onFly}>
              <PlaneTakeoffIcon />
              {bedId !== null ? `Fly to Bed ${bedId} and inspect` : "Add a bed first"}
            </Button>
            <Button variant="outline" disabled={bedId === null || busy} onClick={onPhoto}>
              <CameraIcon />
              {busy ? "Finding plants…" : bedId !== null ? `Photo of Bed ${bedId} from here` : "Add a bed first"}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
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
