"use client";

import { PlaneTakeoffIcon, SquareIcon, VideoIcon } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { DroneStatus } from "@/lib/client";
import { cn } from "@/lib/utils";

import { Mission } from "./drone-camera";

// The flight script warns at this level too (as on the Drone page's camera card).
const LOW_BATTERY_PCT = 20;

/**
 * The drone in a line: where it is, its battery and flight, and sending it to the selected
 * bed. Always shown, so the overview doesn't shift as the drone connects; the live camera is
 * on the Drone page.
 */
export function DroneStrip({
  drone,
  bedId,
  onFly,
  onStop,
  flightError,
}: {
  // As useDrone gives it: undefined until the first answer, null while the backend can't be reached
  drone: DroneStatus | null | undefined;
  // The bed a flight from here inspects
  bedId: number | null;
  onFly: () => void;
  onStop: () => void;
  // Why the last flight couldn't start or stop, if it couldn't
  flightError: string | null;
}) {
  const connected = drone?.connected ?? false;
  const telemetry = connected ? drone?.telemetry : null;
  const mission = drone?.mission ?? null;
  const flying = (mission?.active ?? false) || (drone?.tour ?? null) !== null;

  const where =
    drone === undefined
      ? "Checking the drone…"
      : drone === null
        ? "Can't reach the drone"
        : !drone.connected
          ? "Drone not connected"
          : mission?.active
            ? `Out inspecting Bed ${mission.bed_id}`
            : (telemetry?.height_cm ?? 0) > 0
              ? "Drone flying"
              : "Drone on the pad";

  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
          <span className="flex min-w-0 items-center gap-2">
            <span
              className={cn(
                "size-2 shrink-0 rounded-full",
                !connected
                  ? "bg-muted-foreground/40"
                  : telemetry && telemetry.battery_pct < LOW_BATTERY_PCT
                    ? "bg-amber-500"
                    : "bg-emerald-500",
              )}
            />
            <span className="truncate">{where}</span>
            {telemetry && (
              <span className="text-muted-foreground tabular-nums">{telemetry.battery_pct}%</span>
            )}
            {drone?.sim && <Badge variant="secondary">Simulation</Badge>}
          </span>
          <span className="ml-auto flex items-center gap-1">
            <Button variant="ghost" size="sm" render={<Link href="/drone" />} nativeButton={false}>
              <VideoIcon />
              Live camera
            </Button>
            {flying ? (
              <Button variant="outline" size="sm" onClick={onStop}>
                <SquareIcon />
                Stop
              </Button>
            ) : (
              <Button size="sm" disabled={!connected || bedId === null} onClick={onFly}>
                <PlaneTakeoffIcon />
                {bedId !== null ? `Fly to Bed ${bedId}` : "Add a bed first"}
              </Button>
            )}
          </span>
        </div>
        {mission && <Mission mission={mission} tour={drone?.tour ?? null} />}
        {flightError && <p className="text-sm text-destructive">{flightError}</p>}
      </CardContent>
    </Card>
  );
}
