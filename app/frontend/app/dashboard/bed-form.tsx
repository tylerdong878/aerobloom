"use client";

import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { useSession } from "@/components/session-provider";
import {
  type BedSnapshot,
  gardenCreateBed,
  gardenDeleteBed,
  gardenUpdateBed,
  monitoringListDevices,
} from "@/lib/client";

import { messageOf, useFetch } from "./use-fetch";

// New beds start with the backend's watering defaults; change them in the watering schedule.
const NEW_BED_WATERING = { threshold_pct: 30, water_seconds: 40, auto_water: false };

/** Add a bed (bed is null) or edit one. Open it with a key per bed so the form resets. */
export function BedForm({
  open,
  onOpenChange,
  bed,
  onSaved,
  onDeleted,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  bed: BedSnapshot | null;
  onSaved: (bed: BedSnapshot) => void;
  onDeleted: (id: number) => void;
}) {
  const [crop, setCrop] = useState(bed?.crop ?? "");
  const [plantCount, setPlantCount] = useState(String(bed?.plant_count ?? 3));
  const [plantedOn, setPlantedOn] = useState(bed?.planted_on ?? "");
  const [waypoint, setWaypoint] = useState(bed?.waypoint ?? "");
  const [markerId, setMarkerId] = useState(bed?.marker_id?.toString() ?? "");
  const [deviceId, setDeviceId] = useState(bed?.device_id ?? "");
  const gardenId = useSession().garden.id;
  // The garden's Caretakers, for the one in this bed
  const devices = useFetch(() => monitoringListDevices({ path: { garden_id: gardenId } }), [gardenId]);
  const caretakers = (devices.data ?? []).filter((device) => device.kind === "caretaker");
  const [busy, setBusy] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const fields = {
      crop: crop.trim(),
      plant_count: Number(plantCount),
      planted_on: plantedOn || null,
      waypoint: waypoint.trim() || null,
      marker_id: markerId === "" ? null : Number(markerId),
      device_id: deviceId || null,
    };
    try {
      const { data: saved } = bed
        ? await gardenUpdateBed({ path: { bed_id: bed.id }, body: fields })
        : await gardenCreateBed({ path: { garden_id: gardenId }, body: { ...fields, ...NEW_BED_WATERING } });
      onSaved(saved);
      onOpenChange(false);
    } catch (saveError) {
      setError(messageOf(saveError));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!bed) return;
    setBusy(true);
    setError(null);
    try {
      await gardenDeleteBed({ path: { bed_id: bed.id } });
      onDeleted(bed.id);
      onOpenChange(false);
    } catch (deleteError) {
      setError(messageOf(deleteError));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="overflow-y-auto">
        <form onSubmit={save} className="flex flex-1 flex-col">
          <SheetHeader>
            <SheetTitle>{bed ? `Edit bed ${bed.id}` : "Add bed"}</SheetTitle>
            <SheetDescription>
              {bed
                ? "Watering settings for this bed are in the watering schedule."
                : "It goes in the next free spot on the garden map."}
            </SheetDescription>
          </SheetHeader>

          <div className="flex flex-col gap-4 px-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bed-crop">Crop</Label>
              <Input
                id="bed-crop"
                value={crop}
                onChange={(event) => setCrop(event.target.value)}
                placeholder="Tomato"
                maxLength={40}
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="bed-plants">Plants</Label>
                <Input
                  id="bed-plants"
                  type="number"
                  min={1}
                  max={99}
                  value={plantCount}
                  onChange={(event) => setPlantCount(event.target.value)}
                  required
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="bed-planted">Planted on</Label>
                <Input
                  id="bed-planted"
                  type="date"
                  value={plantedOn}
                  onChange={(event) => setPlantedOn(event.target.value)}
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="bed-waypoint">Drone waypoint</Label>
                <Input
                  id="bed-waypoint"
                  value={waypoint}
                  onChange={(event) => setWaypoint(event.target.value)}
                  placeholder="bed_1"
                  maxLength={40}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="bed-marker">ArUco marker</Label>
                <Input
                  id="bed-marker"
                  type="number"
                  min={0}
                  max={999}
                  value={markerId}
                  onChange={(event) => setMarkerId(event.target.value)}
                  placeholder="1"
                />
              </div>
            </div>
            <p className="-mt-2 text-xs text-muted-foreground">
              The waypoint the drone saves next to this bed, and the id of the marker it films
              there. Optional until the drone flies.
            </p>

            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bed-caretaker">Caretaker</Label>
              <NativeSelect
                id="bed-caretaker"
                value={deviceId}
                onChange={(event) => setDeviceId(event.target.value)}
              >
                <NativeSelectOption value="">None</NativeSelectOption>
                {caretakers.map((device) => (
                  <NativeSelectOption key={device.id} value={device.id}>
                    {device.name ? `${device.name} (${device.id})` : device.id}
                  </NativeSelectOption>
                ))}
                {/* A Caretaker no longer paired with the garden still shows until it's changed */}
                {deviceId && !caretakers.some((device) => device.id === deviceId) && (
                  <NativeSelectOption value={deviceId}>{deviceId}</NativeSelectOption>
                )}
              </NativeSelect>
              <p className="text-xs text-muted-foreground">
                The ESP32 in this bed, for its soil moisture and pump. Pair one first with
                issue_device_token.py in app/backend.
              </p>
            </div>

            {error && (
              <Alert variant="destructive">
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}
          </div>

          <SheetFooter>
            <Button type="submit" disabled={busy || !crop.trim()}>
              {bed ? "Save changes" : "Add bed"}
            </Button>
            {bed &&
              (confirmingDelete ? (
                <div className="flex flex-col gap-2 rounded-lg border p-3">
                  <p className="text-sm">
                    Delete {bed.crop} (bed {bed.id}) with its inspection photos? History
                    entries stay.
                  </p>
                  <div className="flex gap-2">
                    <Button type="button" variant="destructive" disabled={busy} onClick={remove}>
                      Delete bed
                    </Button>
                    <Button type="button" variant="ghost" onClick={() => setConfirmingDelete(false)}>
                      Keep it
                    </Button>
                  </div>
                </div>
              ) : (
                <Button type="button" variant="ghost" onClick={() => setConfirmingDelete(true)}>
                  Delete bed…
                </Button>
              ))}
          </SheetFooter>
        </form>
      </SheetContent>
    </Sheet>
  );
}
