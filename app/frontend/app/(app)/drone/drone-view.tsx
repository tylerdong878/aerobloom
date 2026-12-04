"use client";

import { PlaneIcon } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useEffect, useState } from "react";

import { DroneCamera, HOT_C, LOW_BATTERY_PCT, STEPS, WARM_C } from "@/app/dashboard/drone-camera";
import { useFetch, useNow } from "@/app/dashboard/use-fetch";
import { useInspection } from "@/app/dashboard/use-inspection";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  type BedSnapshot,
  type DroneStatus,
  droneInspectPhoto,
  droneListFlights,
  type Flight,
  gardenListBeds,
} from "@/lib/client";
import { useDrone, useFlightControls } from "@/lib/use-drone";
import { cn } from "@/lib/utils";

import { FlightData, InstrumentPanel, STALE_MS, useTelemetryAge } from "./telemetry";

// The history changes as flights go; often enough to follow a tour
const HISTORY_POLL_MS = 10_000;

const STATUS: Record<Flight["status"], { label: string; dot: string }> = {
  requested: { label: "Requested", dot: "bg-muted-foreground/60" },
  flying: { label: "Flying", dot: "bg-sky-500" },
  completed: { label: "Inspected", dot: "bg-emerald-500" },
  aborted: { label: "Stopped", dot: "bg-muted-foreground/60" },
  failed: { label: "Failed", dot: "bg-red-500" },
};

/** The garden's drone: what it's doing, its live camera and numbers, and every flight it has flown. */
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
  const connected = drone?.connected ?? false;

  return (
    <div className="flex flex-col gap-4">
      <StatusStrip drone={drone} />

      {connected ? (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div className="flex min-w-0 flex-col gap-3">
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

          <div className="flex min-w-0 flex-col gap-4">
            <Card size="sm">
              <CardContent className="flex flex-col gap-2">
                <Label htmlFor="drone-bed">Bed to fly to or photograph</Label>
                <NativeSelect
                  id="drone-bed"
                  value={bedId === null ? "" : String(bedId)}
                  disabled={list.length === 0 || flying}
                  onChange={(event) => setChosenId(Number(event.target.value))}
                >
                  {list.map((bed: BedSnapshot) => (
                    <NativeSelectOption key={bed.id} value={String(bed.id)}>
                      {bed.plant_name} · Bed {bed.id}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
                {list.length === 0 && beds.data !== undefined && (
                  <span className="text-xs text-muted-foreground">
                    <Link href="/beds" className="underline">
                      Add a bed
                    </Link>{" "}
                    to fly to it.
                  </span>
                )}
              </CardContent>
            </Card>
            {drone && <FlightData drone={drone} />}
          </div>
          {drone && (
            <div className="lg:col-span-2">
              <InstrumentPanel drone={drone} />
            </div>
          )}
        </div>
      ) : (
        <NotConnected drone={drone} />
      )}

      <Card>
        <CardHeader>
          <CardTitle>Flights</CardTitle>
          <CardDescription>Every inspection flight, newest first.</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {flights.data && flights.data.length > 0 && <FlightSummary flights={flights.data} />}
          {flights.error && !flights.data && <p className="text-sm text-destructive">{flights.error}</p>}
          {flights.data === undefined ? (
            <Skeleton className="h-40 rounded-lg" />
          ) : flights.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No flights yet. Pick a bed and press &ldquo;Fly to Bed&rdquo;, or set up scheduled flights.
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>When</TableHead>
                  <TableHead>Bed</TableHead>
                  <TableHead>Started by</TableHead>
                  <TableHead>Result</TableHead>
                  <TableHead className="text-right">In the air</TableHead>
                  <TableHead className="text-right">Battery</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {flights.data.map((row) => (
                  <TableRow key={row.id} title={row.error ?? undefined}>
                    <TableCell className="text-muted-foreground tabular-nums">
                      {when(row.requested_at, now, garden.timezone)}
                    </TableCell>
                    <TableCell>
                      {row.bed_id === null ? "–" : (plantName.get(row.bed_id) ?? `Bed ${row.bed_id}`)}
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {row.trigger === "schedule" ? "Schedule" : row.trigger === "manual" ? "You" : "Dry soil"}
                    </TableCell>
                    <TableCell className="max-w-64 whitespace-normal">
                      <span className="flex items-center gap-1.5">
                        <span className={cn("size-2 shrink-0 rounded-full", STATUS[row.status].dot)} />
                        {STATUS[row.status].label}
                      </span>
                      {row.error && <span className="block text-xs text-muted-foreground">{row.error}</span>}
                    </TableCell>
                    <TableCell className="text-right text-muted-foreground tabular-nums">
                      {duration(row) ?? "–"}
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
  );
}

/** One line that says what the drone is doing right now, with anything that needs attention. */
function StatusStrip({ drone }: { drone: DroneStatus | null | undefined }) {
  const telemetry = drone?.connected ? drone.telemetry : null;
  const age = useTelemetryAge(telemetry);
  const quiet = drone?.connected === true && (telemetry === null || (age !== null && age > STALE_MS));
  const mission = drone?.mission ?? null;
  const airborne = !quiet && telemetry !== null && telemetry.height_cm > 0;

  let state: { label: string; detail: string | null; dot: string };
  if (drone === undefined) state = { label: "Checking the drone…", detail: null, dot: "bg-muted-foreground/40" };
  else if (drone === null)
    state = { label: "Can't reach the backend", detail: "Is it running?", dot: "bg-red-500" };
  else if (!drone.connected)
    state = { label: "Drone offline", detail: "The ground station isn't linked", dot: "bg-muted-foreground/40" };
  else if (quiet)
    state = {
      label: "Drone not responding",
      detail: "Check it's on and the drone WiFi is connected",
      dot: "bg-amber-500",
    };
  else if (mission?.active)
    state = {
      label: `Inspecting Bed ${mission.bed_id}`,
      detail: STEPS[mission.state] ?? mission.state,
      dot: "bg-sky-500",
    };
  else if (airborne) state = { label: "Flying", detail: null, dot: "bg-sky-500" };
  else state = { label: "Ready to fly", detail: "On the ground", dot: "bg-emerald-500" };

  const warnings: string[] = [];
  if (telemetry && !quiet) {
    if (telemetry.battery_pct < LOW_BATTERY_PCT) warnings.push(`Battery low · ${telemetry.battery_pct}%`);
    if (telemetry.temp_high_c !== null && telemetry.temp_high_c >= HOT_C)
      warnings.push(`Too hot to take off · ${telemetry.temp_high_c} °C`);
    else if (telemetry.temp_high_c !== null && telemetry.temp_high_c >= WARM_C)
      warnings.push(`Warming up · ${telemetry.temp_high_c} °C`);
  }

  return (
    <Card size="sm">
      <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div className="flex items-center gap-3">
          <span className="relative flex size-3">
            {state.dot !== "bg-muted-foreground/40" && (
              <span className={cn("absolute inset-0 animate-ping rounded-full opacity-50", state.dot)} />
            )}
            <span className={cn("relative size-3 rounded-full", state.dot)} />
          </span>
          <div className="flex flex-col leading-tight">
            <span className="font-semibold">{state.label}</span>
            {state.detail && <span className="text-xs text-muted-foreground">{state.detail}</span>}
          </div>
        </div>
        {drone?.connected && <Fact label="Mode">{drone.sim ? "Simulation" : "Live drone"}</Fact>}
        {drone?.tour && <Fact label="Tour">{drone.tour}</Fact>}
        {warnings.map((warning) => (
          <span
            key={warning}
            className="rounded-md bg-amber-500/10 px-2 py-0.5 text-sm font-medium text-amber-700 dark:text-amber-400"
          >
            {warning}
          </span>
        ))}
        <Link href="/schedule" className="ml-auto text-sm text-muted-foreground hover:text-foreground">
          Flight schedule →
        </Link>
      </CardContent>
    </Card>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <span className="flex items-baseline gap-1.5 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium tabular-nums">{children}</span>
    </span>
  );
}

function NotConnected({ drone }: { drone: DroneStatus | null | undefined }) {
  if (drone === undefined) return <Skeleton className="h-72 rounded-xl" />;
  return (
    <Empty className="border">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <PlaneIcon />
        </EmptyMedia>
        <EmptyTitle>{drone === null ? "Can't reach the backend" : "The drone isn't connected"}</EmptyTitle>
        <EmptyDescription>
          {drone === null
            ? "Check that the backend is running, then this page picks it up by itself."
            : "The camera, controls and live numbers show up here once the drone is linked."}
        </EmptyDescription>
      </EmptyHeader>
      {drone !== null && (
        <ol className="mx-auto flex max-w-md list-decimal flex-col gap-1.5 pl-5 text-left text-sm text-muted-foreground">
          <li>Turn the drone on.</li>
          <li>Connect the ground station&rsquo;s drone WiFi to the drone (TELLO-…).</li>
          <li>
            Start the drone bridge with this garden&rsquo;s drone token (see{" "}
            <code className="text-xs">drone/ros2_ws/README.md</code>).
          </li>
        </ol>
      )}
    </Empty>
  );
}

/** Totals over the flights listed. */
function FlightSummary({ flights }: { flights: Flight[] }) {
  const done = flights.filter((row) => row.status === "completed").length;
  const failed = flights.filter((row) => row.status === "failed").length;
  const seconds = flights.reduce((total, row) => total + (airSeconds(row) ?? 0), 0);
  const finished = done + failed;
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Tile label="Flights" value={String(flights.length)} />
      <Tile label="Inspected" value={String(done)} />
      <Tile label="Success rate" value={finished === 0 ? "–" : `${Math.round((done / finished) * 100)}%`} />
      <Tile label="Time in the air" value={seconds === 0 ? "–" : formatSeconds(seconds)} />
    </div>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-lg border px-3 py-2">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-lg font-semibold tabular-nums">{value}</span>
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

function airSeconds({ took_off_at, landed_at }: Flight) {
  if (!took_off_at || !landed_at) return null;
  return Math.round((Date.parse(landed_at) - Date.parse(took_off_at)) / 1000);
}

/** How long it was in the air, such as "2 min 10 s". */
function duration(row: Flight) {
  const seconds = airSeconds(row);
  return seconds === null ? null : formatSeconds(seconds);
}

function formatSeconds(seconds: number) {
  return seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`;
}
