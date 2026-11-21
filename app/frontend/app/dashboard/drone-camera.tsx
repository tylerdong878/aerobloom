"use client";

import { CameraIcon } from "lucide-react";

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
import type { DroneStatus } from "@/lib/client";
import { cn } from "@/lib/utils";

// MJPEG from FastAPI through the proxy: an <img> plays it with no script. It can't send
// headers, so the sign-in goes in the URL.
const STREAM_URL = "/api/drone/stream";
// The flight script warns at this level too.
const LOW_BATTERY_PCT = 20;

// Shown only while the drone bridge is streaming (see app/backend/routers/drone.py).
export function DroneCamera({
  drone,
  bedId,
  busy,
  onPhoto,
}: {
  drone: DroneStatus;
  // The selected bed, which a photo from here inspects
  bedId: number | null;
  busy: boolean;
  onPhoto: () => void;
}) {
  const telemetry = drone.telemetry;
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
        <Button variant="outline" disabled={bedId === null || busy} onClick={onPhoto}>
          <CameraIcon />
          {busy ? "Finding plants…" : bedId !== null ? `Inspect Bed ${bedId} from this view` : "Add a bed first"}
        </Button>
      </CardContent>
    </Card>
  );
}
