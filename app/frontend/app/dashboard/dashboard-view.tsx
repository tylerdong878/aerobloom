"use client";

import { CalendarClockIcon, CameraIcon, DropletsIcon, SproutIcon, ThermometerIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { api } from "@/lib/api";
import { shrinkPhoto } from "@/lib/photos";
import type { BedSnapshot, HistoryEvent } from "@/lib/types";
import { useDrone } from "@/lib/use-drone";
import { useLatestReading } from "@/lib/use-latest-reading";
import { useSim } from "@/lib/use-sim";
import { cn } from "@/lib/utils";

import { BedForm } from "./bed-form";
import { DroneCamera } from "./drone-camera";
import { GardenMap } from "./garden-map";
import { InspectionPhoto } from "./inspection-photo";
import { PlantPanel } from "./plant-panel";
import { SimPanel } from "./sim-panel";
import { airReadingValid, bedStatus, clock, eventDot, sensorStatus } from "./status";
import { messageOf, useFetch, useNow } from "./use-fetch";
import { WateringSchedule } from "./watering-schedule";

const RECENT_EVENTS = 4;
const PHOTOS_PER_BED = 20;
// After an inspection flight lands, the drone uploads its photos one by one (SAM 3 runs on
// each), so keep reloading for a while to show them as they arrive.
const PHOTO_UPLOAD_WINDOW_MS = 90_000;
const PHOTO_UPLOAD_POLL_MS = 5_000;
// Beds carry their Caretaker's latest soil reading, which changes every few seconds.
const BEDS_POLL_MS = 5_000;

export function DashboardView() {
  // Bumped after any change, so everything that could have changed reloads.
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((current) => current + 1);

  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setTick((current) => current + 1), BEDS_POLL_MS);
    return () => clearInterval(timer);
  }, []);

  const beds = useFetch(api.listBeds, [version, tick]);
  const events = useFetch(() => api.getEvents({ limit: RECENT_EVENTS }), [version, tick]);
  const sensors = useLatestReading();
  const drone = useDrone();
  const { sim, set: setSim } = useSim();
  const now = useNow();

  const [chosenId, setChosenId] = useState<number | null>(null);
  const list = beds.data ?? [];
  const selected =
    list.find((bed) => bed.id === chosenId) ??
    list.find((bed) => bedStatus(bed) === "needs_water") ??
    list[0] ??
    null;
  const selectedId = selected?.id ?? null;

  const photos = useFetch(
    () => (selectedId === null ? Promise.resolve([]) : api.getInspections(selectedId, { limit: PHOTOS_PER_BED })),
    [selectedId, version],
  );

  const [upload, setUpload] = useState<{ bedId: number; error: string | null } | null>(null);
  const uploading = upload !== null && upload.error === null;
  const fileInput = useRef<HTMLInputElement>(null);

  // A photo of the selected bed, from a file or the drone camera, through SAM 3.
  async function inspect(take: (bedId: number) => Promise<unknown>) {
    if (selectedId === null) return;
    const bedId = selectedId;
    setUpload({ bedId, error: null });
    try {
      await take(bedId);
      setUpload(null);
      refresh();
    } catch (error) {
      setUpload({ bedId, error: messageOf(error) });
    }
  }

  const [watering, setWatering] = useState<{ bedId: number; error: string | null } | null>(null);

  async function water() {
    if (!selected) return;
    const bedId = selected.id;
    setWatering({ bedId, error: null });
    try {
      await api.water(bedId, selected.water_seconds);
      setWatering(null);
      refresh();
    } catch (error) {
      setWatering({ bedId, error: messageOf(error) });
    }
  }

  const [flightError, setFlightError] = useState<string | null>(null);

  async function fly() {
    if (selectedId === null) return;
    setFlightError(null);
    try {
      await api.startInspectionFlight(selectedId);
    } catch (error) {
      setFlightError(messageOf(error));
    }
  }

  async function stopFlight() {
    try {
      await api.cancelInspectionFlight();
    } catch (error) {
      setFlightError(messageOf(error));
    }
  }

  const flying = drone?.mission?.active ?? false;
  const wasFlying = useRef(false);
  const [photosDueUntil, setPhotosDueUntil] = useState(0);
  useEffect(() => {
    if (wasFlying.current && !flying) {
      setPhotosDueUntil(Date.now() + PHOTO_UPLOAD_WINDOW_MS);
      refresh();
    }
    wasFlying.current = flying;
  }, [flying]);
  useEffect(() => {
    if (photosDueUntil === 0) return;
    const timer = setInterval(() => {
      if (Date.now() > photosDueUntil) clearInterval(timer);
      else refresh();
    }, PHOTO_UPLOAD_POLL_MS);
    return () => clearInterval(timer);
  }, [photosDueUntil]);

  async function deletePhoto(id: number) {
    await api.deleteInspection(id);
    refresh();
  }

  // The sheets remount with a new key each time they open, so their forms start fresh.
  const [bedForm, setBedForm] = useState<{ open: boolean; bed: BedSnapshot | null; key: number }>({
    open: false,
    bed: null,
    key: 0,
  });
  const openBedForm = (bed: BedSnapshot | null) =>
    setBedForm((current) => ({ open: true, bed, key: current.key + 1 }));
  const [schedule, setSchedule] = useState({ open: false, key: 0 });

  const reading = sensors.latest?.reading;
  const air = reading && airReadingValid(reading) ? reading : undefined;
  const airStatus = sensorStatus(sensors);

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="flex items-center gap-2">
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <SproutIcon className="size-4" />
          </span>
          <span className="text-lg font-semibold">AeroBloom</span>
        </div>
        <Separator orientation="vertical" className="hidden h-5 sm:block" />
        <span className="hidden text-muted-foreground sm:inline">Garden dashboard</span>
        {sim?.enabled && (
          <Badge variant="secondary" title="The backend runs on the drone simulator's garden (AEROBLOOM_SIM=1)">
            Simulation
          </Badge>
        )}

        <div className="ml-auto flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
          <span
            className="flex items-center gap-1.5 text-muted-foreground"
            title={`Caretaker air sensor: ${airStatus.label}`}
          >
            <span className={cn("size-2 rounded-full", airStatus.dot)} />
            <ThermometerIcon className="size-4" />
            <span className="text-foreground tabular-nums">
              {air
                ? `${air.air_temperature_c.toFixed(1)} °C · ${air.air_humidity_percent.toFixed(0)}%`
                : reading
                  ? "Check air sensor"
                  : "–"}
            </span>
          </span>
          <span
            className="flex items-center gap-1.5 text-muted-foreground"
            title={drone?.connected ? "Drone camera streaming" : "The drone bridge isn't streaming"}
          >
            <span className={cn("size-2 rounded-full", drone?.connected ? "bg-emerald-500" : "bg-muted-foreground/40")} />
            {drone?.connected ? (
              <>
                Drone
                {drone.telemetry && (
                  <span className="text-foreground tabular-nums">{drone.telemetry.battery_pct}%</span>
                )}
              </>
            ) : (
              "Drone not connected"
            )}
          </span>
          <ThemeToggle />
        </div>
      </header>

      {sim?.enabled && <SimPanel sim={sim} now={now} onChange={(patch) => void setSim(patch)} />}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <GardenMap
            beds={beds.data}
            error={beds.error}
            selectedId={selectedId}
            onSelect={setChosenId}
            onAdd={() => openBedForm(null)}
            drone={
              !drone?.connected
                ? null
                : flying
                  ? `Out inspecting Bed ${drone.mission?.bed_id}`
                  : drone.telemetry && drone.telemetry.height_cm > 0
                    ? "Drone flying"
                    : "Drone on the pad"
            }
          />
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)]">
            <Button
              size="lg"
              className="h-11"
              disabled={!selected || uploading}
              onClick={() => fileInput.current?.click()}
            >
              <CameraIcon />
              {uploading ? "Finding plants…" : selected ? `Add photo of Bed ${selected.id}` : "Add a bed first"}
            </Button>
            <input
              ref={fileInput}
              type="file"
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) {
                  void inspect(async (bedId) => api.uploadInspection(bedId, await shrinkPhoto(file), file.name));
                }
              }}
            />
            <Button
              size="lg"
              variant="outline"
              className="h-11"
              disabled={!selected?.pump_ready || watering?.error === null}
              title={
                watering?.bedId === selected?.id && watering?.error
                  ? watering.error
                  : selected?.pump_ready
                    ? `Run Bed ${selected.id}'s pump for ${selected.water_seconds} s`
                    : "This bed's Caretaker has no pump connected"
              }
              onClick={() => void water()}
            >
              <DropletsIcon />
              {selected?.pump_ready ? `Water Bed ${selected.id} · ${selected.water_seconds} s` : "Pump not connected"}
            </Button>
            <Button
              size="lg"
              variant="outline"
              className="h-11"
              onClick={() => setSchedule((current) => ({ open: true, key: current.key + 1 }))}
            >
              <CalendarClockIcon />
              Watering schedule
            </Button>
          </div>
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {drone?.connected && (
            <DroneCamera
              drone={drone}
              bedId={selectedId}
              busy={uploading}
              onPhoto={() => void inspect(api.droneInspection)}
              onFly={() => void fly()}
              onStop={() => void stopFlight()}
              flightError={flightError}
            />
          )}
          {selected && (
            <PlantPanel
              bed={selected}
              sensors={sensors}
              now={now}
              onEdit={() => openBedForm(selected)}
            />
          )}
          {selected && (
            <InspectionPhoto
              key={selected.id}
              inspections={photos.data}
              uploading={uploading && upload?.bedId === selected.id}
              error={upload?.bedId === selected.id ? upload.error : (photos.error ?? null)}
              now={now}
              onDelete={deletePhoto}
            />
          )}
        </div>
      </div>

      <Card size="sm">
        <CardContent className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-6">
          <span className="shrink-0 text-muted-foreground">Recent</span>
          {events.data?.items.length === 0 && (
            <span className="text-muted-foreground">Nothing yet. Inspection photos show up here.</span>
          )}
          {events.error && !events.data && <span className="text-muted-foreground">{events.error}</span>}
          <ul className="flex min-w-0 flex-col gap-2 sm:flex-row sm:gap-6 sm:overflow-x-auto">
            {events.data?.items.map((event) => (
              <li key={event.id} className="flex shrink-0 items-center gap-2" title={event.detail}>
                <span className={cn("size-2 rounded-full", eventDot(event))} />
                {describe(event)}
                <span className="text-xs text-muted-foreground tabular-nums">{when(event.ts, now)}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {bedForm.key > 0 && (
        <BedForm
          key={bedForm.key}
          open={bedForm.open}
          onOpenChange={(open) => setBedForm((current) => ({ ...current, open }))}
          bed={bedForm.bed}
          onSaved={(bed) => {
            setChosenId(bed.id);
            refresh();
          }}
          onDeleted={() => {
            setChosenId(null);
            refresh();
          }}
        />
      )}
      {schedule.key > 0 && (
        <WateringSchedule
          key={schedule.key}
          open={schedule.open}
          onOpenChange={(open) => setSchedule((current) => ({ ...current, open }))}
          beds={list}
          onSaved={refresh}
        />
      )}
    </div>
  );
}

function describe(event: HistoryEvent) {
  const bed = event.bed_id !== null ? `Bed ${event.bed_id}` : "Garden";
  if (event.type === "inspect") return `${bed} inspected`;
  if (event.type === "flight") return `${bed}: drone flight ${event.result === "Done" ? "done" : "failed"}`;
  return `${bed}: ${event.detail}`;
}

/** Time for today's events, the date for older ones. */
function when(iso: string, now: number) {
  const date = new Date(iso);
  if (now > 0 && new Date(now).toDateString() === date.toDateString()) return clock(iso);
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}
