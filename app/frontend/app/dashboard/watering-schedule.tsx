"use client";

import { PlusIcon, XIcon } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Separator } from "@/components/ui/separator";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api";
import type { BedSnapshot, InspectionFlight, Schedule } from "@/lib/types";
import { cn } from "@/lib/utils";

import { messageOf, useFetch } from "./use-fetch";

type BedWatering = Pick<BedSnapshot, "threshold_pct" | "water_seconds" | "auto_water">;
type Settings = Pick<Schedule, "mode" | "rules" | "fixed" | "flights">;

// 0 is Sunday, as the backend stores it
const WEEKDAYS = ["S", "M", "T", "W", "T", "F", "S"];
const WEEKDAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const sliderValue = (value: number | readonly number[]) => (Array.isArray(value) ? value[0] : (value as number));

/**
 * Per-bed watering and the garden-wide schedule, saved together. Mount it with a new key
 * each time it opens so the draft starts from the latest beds.
 */
export function WateringSchedule({
  open,
  onOpenChange,
  beds,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  beds: BedSnapshot[];
  onSaved: () => void;
}) {
  const [watering, setWatering] = useState<Record<number, BedWatering>>(() =>
    Object.fromEntries(
      beds.map((bed) => [
        bed.id,
        { threshold_pct: bed.threshold_pct, water_seconds: bed.water_seconds, auto_water: bed.auto_water },
      ]),
    ),
  );
  const schedule = useFetch(api.getSchedule, []);
  const loadError = schedule.error;
  const [settings, setSettings] = useState<Settings | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  // Start the draft from the saved schedule once it arrives.
  if (settings === null && schedule.data) {
    const { mode, rules, fixed, flights } = schedule.data;
    setSettings({ mode, rules, fixed, flights });
  }

  function changeBed(id: number, change: Partial<BedWatering>) {
    setWatering((current) => ({ ...current, [id]: { ...current[id], ...change } }));
  }

  function change(update: (current: Settings) => Settings) {
    setSettings((current) => (current ? update(current) : current));
  }

  function changeFlight(id: number, update: Partial<InspectionFlight>) {
    change((current) => ({
      ...current,
      flights: current.flights.map((flight) => (flight.id === id ? { ...flight, ...update } : flight)),
    }));
  }

  async function save() {
    if (!settings) return;
    setSaving(true);
    setSaveError(null);
    try {
      const changed = beds.filter((bed) => {
        const draft = watering[bed.id];
        return (
          draft.threshold_pct !== bed.threshold_pct ||
          draft.water_seconds !== bed.water_seconds ||
          draft.auto_water !== bed.auto_water
        );
      });
      await Promise.all(changed.map((bed) => api.updateBed(bed.id, watering[bed.id])));
      await api.updateSchedule(settings);
      onSaved();
      onOpenChange(false);
    } catch (error) {
      setSaveError(messageOf(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="overflow-y-auto">
        <SheetHeader>
          <SheetTitle>Watering schedule</SheetTitle>
          <SheetDescription>
            Settings are saved now. The pump and drone aren&apos;t connected yet, so nothing
            runs on this schedule until they are.
          </SheetDescription>
        </SheetHeader>

        <div className="flex flex-col gap-5 px-4">
          <Section title="When to water">
            <div className="grid grid-cols-2 gap-2">
              {(["smart", "fixed"] as const).map((mode) => (
                <Button
                  key={mode}
                  type="button"
                  variant={settings?.mode === mode ? "default" : "outline"}
                  disabled={!settings}
                  onClick={() => change((current) => ({ ...current, mode }))}
                >
                  {mode === "smart" ? "When soil is dry" : "At set times"}
                </Button>
              ))}
            </div>
            {settings?.mode === "smart" && (
              <p className="text-xs text-muted-foreground">
                Each bed with auto watering on gets water when its soil drops below its
                threshold. Needs the soil probe.
              </p>
            )}
            {settings?.mode === "fixed" && (
              <div className="flex flex-col gap-3">
                <div className="flex items-center gap-3">
                  <Label htmlFor="fixed-time" className="w-20 shrink-0">
                    Time
                  </Label>
                  <Input
                    id="fixed-time"
                    type="time"
                    className="w-32"
                    value={settings.fixed.time}
                    onChange={(event) =>
                      change((current) => ({ ...current, fixed: { ...current.fixed, time: event.target.value } }))
                    }
                  />
                </div>
                <div className="flex items-center gap-3">
                  <span className="w-20 shrink-0 text-sm font-medium">Days</span>
                  <div className="flex gap-1">
                    {WEEKDAYS.map((letter, day) => {
                      const on = settings.fixed.days.includes(day);
                      return (
                        <button
                          key={day}
                          type="button"
                          aria-pressed={on}
                          aria-label={WEEKDAY_NAMES[day]}
                          onClick={() =>
                            change((current) => ({
                              ...current,
                              fixed: {
                                ...current.fixed,
                                days: on
                                  ? current.fixed.days.filter((d) => d !== day)
                                  : [...current.fixed.days, day].sort(),
                              },
                            }))
                          }
                          className={cn(
                            "size-8 rounded-md border text-xs font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                            on ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                          )}
                        >
                          {letter}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}
          </Section>

          <Separator />

          <Section title="Beds">
            {beds.length === 0 && <p className="text-xs text-muted-foreground">Add a bed first.</p>}
            {beds.map((bed) => {
              const draft = watering[bed.id];
              return (
                <div key={bed.id} className="flex flex-col gap-2">
                  <div className="flex items-center justify-between gap-4">
                    <Label htmlFor={`auto-${bed.id}`}>
                      {bed.crop} · Bed {bed.id}
                    </Label>
                    <span className="flex items-center gap-2 text-xs text-muted-foreground">
                      Auto
                      <Switch
                        id={`auto-${bed.id}`}
                        checked={draft.auto_water}
                        onCheckedChange={(auto_water) => changeBed(bed.id, { auto_water })}
                      />
                    </span>
                  </div>
                  <SliderRow
                    label="Water below"
                    value={draft.threshold_pct}
                    shown={`${draft.threshold_pct}%`}
                    min={5}
                    max={80}
                    step={5}
                    disabled={!draft.auto_water}
                    onChange={(threshold_pct) => changeBed(bed.id, { threshold_pct })}
                    aria={`Watering threshold for bed ${bed.id}`}
                  />
                  <SliderRow
                    label="Run pump"
                    value={draft.water_seconds}
                    shown={`${draft.water_seconds} s`}
                    min={5}
                    max={120}
                    step={5}
                    disabled={!draft.auto_water}
                    onChange={(water_seconds) => changeBed(bed.id, { water_seconds })}
                    aria={`Pump run time for bed ${bed.id}`}
                  />
                </div>
              );
            })}
          </Section>

          <Separator />

          <Section title="Rules">
            {settings ? (
              <>
                <div className="flex items-center gap-3">
                  <span className="w-28 shrink-0 text-sm font-medium">Quiet hours</span>
                  <Input
                    type="time"
                    className="w-28"
                    aria-label="Quiet hours start"
                    value={settings.rules.quiet_start}
                    onChange={(event) =>
                      change((current) => ({ ...current, rules: { ...current.rules, quiet_start: event.target.value } }))
                    }
                  />
                  <span className="text-muted-foreground">to</span>
                  <Input
                    type="time"
                    className="w-28"
                    aria-label="Quiet hours end"
                    value={settings.rules.quiet_end}
                    onChange={(event) =>
                      change((current) => ({ ...current, rules: { ...current.rules, quiet_end: event.target.value } }))
                    }
                  />
                </div>
                <div className="flex items-center gap-3">
                  <Label htmlFor="max-runs" className="w-28 shrink-0">
                    Max runs a day
                  </Label>
                  <Input
                    id="max-runs"
                    type="number"
                    min={1}
                    max={10}
                    className="w-20"
                    value={settings.rules.max_runs_per_day}
                    onChange={(event) =>
                      change((current) => ({
                        ...current,
                        rules: { ...current.rules, max_runs_per_day: Number(event.target.value) },
                      }))
                    }
                  />
                </div>
                <div className="flex items-center justify-between gap-4">
                  <Label htmlFor="flag-watering">Water when a photo shows stress</Label>
                  <Switch
                    id="flag-watering"
                    checked={settings.rules.drone_flag_watering}
                    onCheckedChange={(drone_flag_watering) =>
                      change((current) => ({ ...current, rules: { ...current.rules, drone_flag_watering } }))
                    }
                  />
                </div>
                <SliderRow
                  label="Stress above"
                  value={settings.rules.drone_flag_stress}
                  shown={settings.rules.drone_flag_stress.toFixed(2)}
                  min={0}
                  max={1}
                  step={0.05}
                  disabled={!settings.rules.drone_flag_watering}
                  onChange={(drone_flag_stress) =>
                    change((current) => ({ ...current, rules: { ...current.rules, drone_flag_stress } }))
                  }
                  aria="Stress that triggers watering"
                />
              </>
            ) : (
              <Loading error={loadError} />
            )}
          </Section>

          <Separator />

          <Section title="Inspection flights">
            {settings ? (
              <>
                {settings.flights.length === 0 && (
                  <p className="text-xs text-muted-foreground">No flights planned.</p>
                )}
                {settings.flights.map((flight) => (
                  <div key={flight.id} className="flex flex-wrap items-center gap-2">
                    <Switch
                      checked={flight.active}
                      onCheckedChange={(active) => changeFlight(flight.id, { active })}
                      aria-label={`Flight at ${flight.time} on`}
                    />
                    <Input
                      type="time"
                      className="w-28"
                      aria-label="Flight time"
                      value={flight.time}
                      onChange={(event) => changeFlight(flight.id, { time: event.target.value })}
                    />
                    <NativeSelect
                      aria-label="Flight days"
                      value={flight.days}
                      onChange={(event) =>
                        changeFlight(flight.id, { days: event.target.value as InspectionFlight["days"] })
                      }
                    >
                      <NativeSelectOption value="daily">Every day</NativeSelectOption>
                      <NativeSelectOption value="weekdays">Weekdays</NativeSelectOption>
                      <NativeSelectOption value="weekends">Weekends</NativeSelectOption>
                    </NativeSelect>
                    <NativeSelect
                      aria-label="Beds to inspect"
                      value={flight.scope}
                      onChange={(event) =>
                        changeFlight(flight.id, { scope: event.target.value as InspectionFlight["scope"] })
                      }
                    >
                      <NativeSelectOption value="all">All beds</NativeSelectOption>
                      <NativeSelectOption value="flagged">Flagged beds</NativeSelectOption>
                    </NativeSelect>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Remove flight at ${flight.time}`}
                      onClick={() =>
                        change((current) => ({
                          ...current,
                          flights: current.flights.filter((other) => other.id !== flight.id),
                        }))
                      }
                    >
                      <XIcon />
                    </Button>
                  </div>
                ))}
                <Button
                  type="button"
                  variant="outline"
                  className="self-start"
                  onClick={() =>
                    change((current) => ({
                      ...current,
                      flights: [
                        ...current.flights,
                        {
                          id: Math.max(0, ...current.flights.map((flight) => flight.id)) + 1,
                          time: "09:00",
                          days: "daily",
                          scope: "all",
                          active: true,
                        },
                      ],
                    }))
                  }
                >
                  <PlusIcon />
                  Add flight
                </Button>
              </>
            ) : (
              <Loading error={loadError} />
            )}
          </Section>

          {saveError && (
            <Alert variant="destructive">
              <AlertDescription>{saveError}</AlertDescription>
            </Alert>
          )}
        </div>

        <SheetFooter>
          <Button onClick={save} disabled={!settings || saving}>
            {saving ? "Saving…" : "Save schedule"}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h3>
      {children}
    </section>
  );
}

function SliderRow({
  label,
  value,
  shown,
  min,
  max,
  step,
  disabled,
  onChange,
  aria,
}: {
  label: string;
  value: number;
  shown: string;
  min: number;
  max: number;
  step: number;
  disabled?: boolean;
  onChange: (value: number) => void;
  aria: string;
}) {
  return (
    <div className="flex items-center gap-3 text-xs text-muted-foreground">
      <span className="w-24 shrink-0">{label}</span>
      <Slider
        value={[value]}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onValueChange={(next) => onChange(sliderValue(next))}
        aria-label={aria}
      />
      <span className="w-10 text-right text-foreground tabular-nums">{shown}</span>
    </div>
  );
}

function Loading({ error }: { error: string | null }) {
  return error ? (
    <p className="text-xs text-destructive">{error}</p>
  ) : (
    <Skeleton className="h-16 rounded-lg" />
  );
}
