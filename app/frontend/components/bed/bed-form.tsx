"use client";

import { PencilIcon, PlusIcon } from "lucide-react";
import { useState } from "react";

import { ConfirmAction } from "@/components/confirm-action";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";
import { fmtLiters } from "@/lib/format";
import { litersFor } from "@/lib/garden";
import type { BedInput, BedSnapshot } from "@/lib/types";

const EMPTY: BedInput = {
  crop: "",
  planted_on: null,
  plant_count: 1,
  threshold_pct: 30,
  water_seconds: 40,
  auto_water: false,
  waypoint: null,
};

const field = "h-11 rounded-btn bg-white text-[15px]";
const single = (value: number | readonly number[]) => (Array.isArray(value) ? value[0] : (value as number));

/** Add a bed, or edit one (and delete it) when `bed` is given. */
export function BedForm({
  bed,
  onSaved,
  onDeleted,
  size = "touch",
  variant,
}: {
  bed?: BedSnapshot;
  onSaved: (bed: BedSnapshot) => void;
  onDeleted?: () => void;
  size?: "touch" | "touch-sm";
  variant?: "default" | "outline";
}) {
  const editing = !!bed;
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<BedInput>(EMPTY);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<BedInput>) => setForm((prev) => ({ ...prev, ...patch }));

  async function save() {
    setPending(true);
    setError(null);
    const input = { ...form, crop: form.crop.trim(), waypoint: form.waypoint?.trim() || null };
    try {
      const saved = bed ? await api.updateBed(bed.id, input) : await api.createBed(input);
      onSaved(saved);
      setOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (pending) return;
        setOpen(next);
        if (next) {
          setError(null);
          setForm(
            bed
              ? {
                  crop: bed.crop,
                  planted_on: bed.planted_on,
                  plant_count: bed.plant_count,
                  threshold_pct: bed.threshold_pct,
                  water_seconds: bed.water_seconds,
                  auto_water: bed.auto_water,
                  waypoint: bed.waypoint,
                }
              : EMPTY,
          );
        }
      }}
    >
      <DialogTrigger render={<Button variant={variant ?? (editing ? "outline" : "default")} size={size} />}>
        {editing ? <PencilIcon aria-hidden /> : <PlusIcon aria-hidden />}
        {editing ? "Edit" : "Add bed"}
      </DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] gap-5 overflow-y-auto p-5 sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="text-lg font-bold">{editing ? `Edit Bed ${bed.id}` : "Add a bed"}</DialogTitle>
          <DialogDescription className="text-sm text-ink-muted">
            {editing
              ? "Changes apply to the next watering run and inspection."
              : "A bed is a raised bed, pot or row the drone inspects and the Caretaker waters."}
          </DialogDescription>
        </DialogHeader>

        <form
          id="bed-form"
          className="flex flex-col gap-5"
          onSubmit={(e) => {
            e.preventDefault();
            if (form.crop.trim()) void save();
          }}
        >
          <div className="grid gap-4 sm:grid-cols-[1fr_110px]">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="bed-crop" className="text-sm font-semibold">
                Crop
              </label>
              <Input
                id="bed-crop"
                required
                maxLength={40}
                placeholder="Tomato"
                value={form.crop}
                onChange={(e) => set({ crop: e.target.value })}
                className={field}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="bed-plants" className="text-sm font-semibold">
                Plants
              </label>
              <Input
                id="bed-plants"
                type="number"
                min={1}
                max={99}
                value={form.plant_count}
                onChange={(e) => set({ plant_count: Math.max(1, Math.min(99, Number(e.target.value) || 1)) })}
                className={`${field} font-mono`}
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="bed-planted" className="text-sm font-semibold">
                Planted on <span className="font-normal text-ink-muted">(optional)</span>
              </label>
              <Input
                id="bed-planted"
                type="date"
                value={form.planted_on ?? ""}
                onChange={(e) => set({ planted_on: e.target.value || null })}
                className={field}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor="bed-waypoint" className="text-sm font-semibold">
                Drone waypoint <span className="font-normal text-ink-muted">(optional)</span>
              </label>
              <Input
                id="bed-waypoint"
                maxLength={40}
                placeholder="bed_1"
                value={form.waypoint ?? ""}
                onChange={(e) => set({ waypoint: e.target.value })}
                className={`${field} font-mono`}
              />
            </div>
          </div>
          <p className="-mt-3 text-xs text-ink-muted">
            The waypoint is the name you saved next to this bed while mapping (
            <span className="font-mono">waypoint save bed_1</span>). Missions fly there to inspect it.
          </p>

          <div>
            <div className="flex justify-between text-sm font-semibold">
              <span id="bed-threshold">Dry below</span>
              <span className="font-mono">{form.threshold_pct}% moisture</span>
            </div>
            <Slider
              aria-labelledby="bed-threshold"
              className="mt-3"
              min={5}
              max={80}
              step={1}
              value={[form.threshold_pct]}
              onValueChange={(v) => set({ threshold_pct: single(v) })}
            />
          </div>

          <div>
            <div className="flex justify-between text-sm font-semibold">
              <span id="bed-duration">Water for</span>
              <span className="font-mono">{form.water_seconds} s</span>
            </div>
            <Slider
              aria-labelledby="bed-duration"
              className="mt-3"
              min={5}
              max={120}
              step={5}
              value={[form.water_seconds]}
              onValueChange={(v) => set({ water_seconds: single(v) })}
            />
            <p className="mt-2 text-xs text-ink-muted">About {fmtLiters(litersFor(form.water_seconds))} per run</p>
          </div>

          <div className="flex items-center justify-between gap-3">
            <span id="bed-auto" className="text-sm font-semibold">
              Water automatically when dry
            </span>
            <Switch
              size="lg"
              aria-labelledby="bed-auto"
              checked={form.auto_water}
              onCheckedChange={(checked) => set({ auto_water: checked })}
              className="data-checked:bg-ok data-unchecked:bg-line-strong"
            />
          </div>
        </form>

        {error && (
          <p role="alert" className="rounded-lg bg-alert-soft px-3 py-2 text-sm text-alert-text">
            {error}
          </p>
        )}

        <DialogFooter className="-mx-5 -mb-5 bg-bg p-4 sm:justify-between">
          {editing && onDeleted ? (
            <ConfirmAction
              variant="ghost"
              confirmVariant="danger"
              className="text-alert-text hover:text-alert-text"
              title={`Delete Bed ${bed.id}?`}
              description="This removes the bed with its inspections and watering runs. Past events stay in History."
              confirmLabel="Delete bed"
              pendingLabel="Deleting…"
              onConfirm={async () => {
                await api.deleteBed(bed.id);
                setOpen(false);
                onDeleted();
              }}
            >
              Delete bed
            </ConfirmAction>
          ) : (
            <span />
          )}
          <div className="flex flex-col-reverse gap-2 sm:flex-row">
            <Button variant="outline" size="touch" onClick={() => setOpen(false)} disabled={pending}>
              Cancel
            </Button>
            <Button type="submit" form="bed-form" size="touch" disabled={pending || !form.crop.trim()}>
              {pending ? "Saving…" : editing ? "Save changes" : "Add bed"}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
