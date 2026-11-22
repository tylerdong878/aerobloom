"use client";

import { PlaneIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { DroneCamera } from "@/app/dashboard/drone-camera";
import { useFetch, useNow } from "@/app/dashboard/use-fetch";
import { useInspection } from "@/app/dashboard/use-inspection";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { type BedSnapshot, droneInspectPhoto, droneListFlights, type Flight, gardenListBeds } from "@/lib/client";
import { useDrone, useFlightControls } from "@/lib/use-drone";
import { cn } from "@/lib/utils";

// The history changes as flights go; often enough to follow a tour
const HISTORY_POLL_MS = 10_000;

const STATUS: Record<Flight["status"], { label: string; dot: string }> = {
  requested: { label: "Requested", dot: "bg-muted-foreground/60" },
  flying: { label: "Flying", dot: "bg-sky-500" },
  completed: { label: "Inspected", dot: "bg-emerald-500" },
  aborted: { label: "Stopped", dot: "bg-muted-foreground/60" },
  failed: { label: "Failed", dot: "bg-red-500" },
};

/** The garden's drone: its live camera and inspection flights, and every flight it has flown. */
export function DroneView() {
  const { garden } = useSession();
  const drone = useDrone(garden.id);
  const flight = useFlightControls(garden.id);
  const now = useNow();
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setTick((current) => current + 1), HISTORY_POLL_MS);
    return () => clearInterval(timer);
  }, []);

  const beds = useFetch(() => gardenListBeds({ path: { garden_id: garden.id } }), [garden.id]);
  const flying = drone?.mission?.active ?? false;
  const flights = useFetch(
    () => droneListFlights({ query: { garden_id: garden.id, limit: 50 } }),
    [garden.id, tick, flying, drone?.mission?.bed_id],
  );
  const [chosenId, setChosenId] = useState<number | null>(null);
  const list = beds.data ?? [];
  const bedId = (list.find((bed) => bed.id === chosenId) ?? list[0])?.id ?? null;
  const inspection = useInspection(() => {});
  const plantName = new Map(list.map((bed) => [bed.id, bed.plant_name]));

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className={cn("size-2 rounded-full", drone?.connected ? "bg-emerald-500" : "bg-muted-foreground/40")} />
          {drone === undefined
            ? "Checking the drone…"
            : drone === null
              ? "Can't reach the backend"
              : drone.connected
                ? `Connected${drone.telemetry ? ` · battery ${drone.telemetry.battery_pct}%` : ""}`
                : "The drone bridge isn't connected"}
        </span>
        {drone?.sim && <Badge variant="secondary">Simulation</Badge>}
        <Link href="/schedule" className="ml-auto hover:text-foreground">
          Flight schedule →
        </Link>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        {drone?.connected ? (
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-3">
              <Label htmlFor="drone-bed" className="shrink-0">
                Bed
              </Label>
              <NativeSelect
                id="drone-bed"
                value={bedId === null ? "" : String(bedId)}
                disabled={list.length === 0}
                onChange={(event) => setChosenId(Number(event.target.value))}
              >
                {list.map((bed: BedSnapshot) => (
                  <NativeSelectOption key={bed.id} value={String(bed.id)}>
                    {bed.plant_name} · Bed {bed.id}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
            <DroneCamera
              drone={drone}
              bedId={bedId}
              busy={inspection.busy}
              onPhoto={() =>
                bedId !== null &&
                void inspection.inspect(bedId, (id) => droneInspectPhoto({ body: { bed_id: id } }))
              }
              onFly={() => bedId !== null && void flight.fly(bedId)}
              onStop={() => void flight.stop()}
              flightError={flight.error}
            />
            {inspection.upload?.error && (
              <Alert variant="destructive">
                <AlertDescription>{inspection.upload.error}</AlertDescription>
              </Alert>
            )}
          </div>
        ) : (
          <Empty className="border">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <PlaneIcon />
              </EmptyMedia>
              <EmptyTitle>Drone not connected</EmptyTitle>
              <EmptyDescription>
                Its ground station connects here once the drone bridge runs with this garden&rsquo;s
                drone token (AEROBLOOM_DEVICE_TOKEN; see drone/ros2_ws/README.md). The simulator&rsquo;s
                drone connects to the Simulation garden.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}

        <Card>
          <CardHeader>
            <CardTitle>Flights</CardTitle>
            <CardDescription>Every inspection flight, newest first.</CardDescription>
          </CardHeader>
          <CardContent>
            {flights.error && !flights.data && <p className="text-sm text-destructive">{flights.error}</p>}
            {flights.data === undefined ? (
              <Skeleton className="h-40 rounded-lg" />
            ) : flights.data.length === 0 ? (
              <p className="text-sm text-muted-foreground">No flights yet.</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>When</TableHead>
                    <TableHead>Bed</TableHead>
                    <TableHead>How</TableHead>
                    <TableHead>Result</TableHead>
                    <TableHead className="text-right">Battery</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {flights.data.map((row) => (
                    <TableRow key={row.id} title={row.error ?? undefined}>
                      <TableCell className="text-muted-foreground tabular-nums">
                        {when(row.requested_at, now, garden.timezone)}
                        {duration(row) && <span className="block text-xs">{duration(row)}</span>}
                      </TableCell>
                      <TableCell>
                        {row.bed_id === null ? "–" : (plantName.get(row.bed_id) ?? `Bed ${row.bed_id}`)}
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {row.trigger === "schedule" ? "Scheduled" : row.trigger === "manual" ? "By hand" : "Soil dry"}
                      </TableCell>
                      <TableCell className="max-w-56 whitespace-normal">
                        <span className="flex items-center gap-1.5">
                          <span className={cn("size-2 shrink-0 rounded-full", STATUS[row.status].dot)} />
                          {STATUS[row.status].label}
                        </span>
                        {row.error && <span className="block text-xs text-muted-foreground">{row.error}</span>}
                      </TableCell>
                      <TableCell className="text-right text-muted-foreground tabular-nums">
                        {row.battery_start_pct !== null && row.battery_end_pct !== null
                          ? `${row.battery_start_pct}% → ${row.battery_end_pct}%`
                          : "–"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function when(iso: string, now: number, timeZone: string) {
  const date = new Date(iso);
  const sameDay = now > 0 && new Date(now).toDateString() === date.toDateString();
  return date.toLocaleString([], {
    ...(sameDay ? {} : { month: "short", day: "numeric" }),
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone,
  });
}

/** How long it was in the air, such as "2 min 10 s". */
function duration({ took_off_at, landed_at }: Flight) {
  if (!took_off_at || !landed_at) return null;
  const seconds = Math.round((Date.parse(landed_at) - Date.parse(took_off_at)) / 1000);
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
