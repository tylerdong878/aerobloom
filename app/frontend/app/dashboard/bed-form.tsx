"use client";

import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { api } from "@/lib/api";
import type { BedSnapshot } from "@/lib/types";

import { messageOf } from "./use-fetch";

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
  const [sensorId, setSensorId] = useState(bed?.sensor_id ?? "");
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
      sensor_id: sensorId.trim() || null,
    };
    try {
      const saved = bed
        ? await api.updateBed(bed.id, fields)
        : await api.createBed({ ...fields, ...NEW_BED_WATERING });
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
      await api.deleteBed(bed.id);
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
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bed-waypoint">Drone waypoint</Label>
              <Input
                id="bed-waypoint"
                value={waypoint}
                onChange={(event) => setWaypoint(event.target.value)}
                placeholder="bed_1"
                maxLength={40}
              />
              <p className="text-xs text-muted-foreground">
                The waypoint the drone saves next to this bed. Optional until the drone flies.
              </p>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bed-sensor">Caretaker</Label>
              <Input
                id="bed-sensor"
                value={sensorId}
                onChange={(event) => setSensorId(event.target.value)}
                placeholder="aerobloom_esp32_01"
                maxLength={40}
              />
              <p className="text-xs text-muted-foreground">
                The device ID of the ESP32 in this bed, for its soil moisture and pump. Optional.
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
