"use client";

import { useState } from "react";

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
import { NativeSelect } from "@/components/ui/native-select";
import { Slider } from "@/components/ui/slider";
import { api } from "@/lib/api";
import { fmtLiters } from "@/lib/format";
import { litersFor } from "@/lib/garden";
import { useLive } from "@/lib/socket";
import { bedStatus, STATUS_LOOK } from "@/lib/status";
import type { BedSnapshot } from "@/lib/types";

/** Manual watering for any bed, defaulting to the one that needs it most. */
export function WaterNow({ beds, suggested }: { beds: BedSnapshot[]; suggested: BedSnapshot | null }) {
  const live = useLive();
  const [open, setOpen] = useState(false);
  const [bedId, setBedId] = useState<number | null>(null);
  const [seconds, setSeconds] = useState<number | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const bed = beds.find((b) => b.id === bedId) ?? suggested ?? beds[0];
  const duration = seconds ?? bed?.water_seconds ?? 40;
  const busy = live.node?.pump === "running";

  async function start() {
    if (!bed) return;
    setPending(true);
    setError(null);
    try {
      await api.water(bed.id, duration);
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
          setBedId(null);
          setSeconds(null);
          setError(null);
        }
      }}
    >
      <DialogTrigger render={<Button variant="outline" size="touch" disabled={!beds.length} />}>
        Water now
      </DialogTrigger>
      <DialogContent className="gap-5 p-5 sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="text-lg font-bold">Water a bed</DialogTitle>
          <DialogDescription className="text-sm text-ink-muted">
            Runs the pump once, right away. Auto watering settings stay as they are.
          </DialogDescription>
        </DialogHeader>

        {bed && (
          <div className="flex flex-col gap-5">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="water-bed" className="text-sm font-semibold">
                Bed
              </label>
              <NativeSelect
                id="water-bed"
                className="w-full [&_select]:h-11 [&_select]:rounded-btn [&_select]:bg-white [&_select]:text-[15px]"
                value={bed.id}
                onChange={(e) => {
                  setBedId(Number(e.target.value));
                  setSeconds(null);
                }}
              >
                {beds.map((b) => {
                  const s = bedStatus(b);
                  return (
                    <option key={b.id} value={b.id}>
                      Bed {b.id} · {b.crop} · {b.moisture_pct ?? "—"}%{s ? ` · ${STATUS_LOOK[s].label}` : ""}
                    </option>
                  );
                })}
              </NativeSelect>
            </div>
            <div>
              <div className="flex justify-between text-sm font-semibold">
                <span id="water-duration">Run pump for</span>
                <span className="font-mono">{duration} s</span>
              </div>
              <Slider
                aria-labelledby="water-duration"
                className="mt-3"
                min={10}
                max={90}
                step={5}
                value={[duration]}
                onValueChange={(value) => setSeconds(Array.isArray(value) ? value[0] : value)}
              />
              <p className="mt-2 text-xs text-ink-muted">About {fmtLiters(litersFor(duration))} at the current flow rate</p>
            </div>
          </div>
        )}

        {(error || busy) && (
          <p role="alert" className="rounded-lg bg-alert-soft px-3 py-2 text-sm text-alert-text">
            {error ?? `The pump is busy watering Bed ${live.node?.pump_bed_id}. Try again when it finishes.`}
          </p>
        )}

        <DialogFooter className="-mx-5 -mb-5 bg-bg p-4">
          <Button variant="outline" size="touch" onClick={() => setOpen(false)} disabled={pending}>
            Cancel
          </Button>
          <Button size="touch" onClick={start} disabled={pending || busy || !bed}>
            {pending ? "Starting…" : bed ? `Water Bed ${bed.id} for ${duration} s` : "Water"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
