"use client";

import { InfoIcon, PlusIcon, XIcon } from "lucide-react";
import { useState } from "react";

import { messageOf, useFetch } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import {
  type BedSnapshot,
  gardenListBeds,
  gardenUpdateBed,
  type InspectionFlight,
  type Schedule,
  scheduleGetSchedule,
  scheduleUpdateSchedule,
} from "@/lib/client";
import { cn } from "@/lib/utils";

import { WeekCalendar } from "./week-calendar";

type BedWatering = Pick<BedSnapshot, "threshold_pct" | "water_seconds" | "auto_water">;
type Settings = Pick<Schedule, "mode" | "rules" | "fixed" | "flights">;
/** Everything the page edits: the garden's schedule and each bed's watering. */
type Draft = { settings: Settings; beds: Record<number, BedWatering> };

// 0 is Sunday, as the backend stores it
const WEEKDAYS = ["S", "M", "T", "W", "T", "F", "S"];
const WEEKDAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const sliderValue = (value: number | readonly number[]) => (Array.isArray(value) ? value[0] : (value as number));
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

const wateringOf = (bed: BedSnapshot): BedWatering => ({
  threshold_pct: bed.threshold_pct,
  water_seconds: bed.water_seconds,
  auto_water: bed.auto_water,
});

function draftFrom(schedule: Schedule, beds: BedSnapshot[]): Draft {
  const { mode, rules, fixed, flights } = schedule;
  return {
    settings: { mode, rules, fixed, flights },
    beds: Object.fromEntries(beds.map((bed) => [bed.id, wateringOf(bed)])),
  };
}

/**
 * When to water each bed and when the drone flies, edited in place and saved together.
 * Only the garden's owner changes the schedule itself; any member can change a bed's watering.
 * The page starts afresh for each garden (GardenScope), so a draft never carries over.
 */
export function ScheduleView() {
  const { garden } = useSession();
  const owner = garden.role === "owner";
  const [version, setVersion] = useState(0);
  const schedule = useFetch(() => scheduleGetSchedule({ path: { garden_id: garden.id } }), [garden.id, version]);
  const beds = useFetch(() => gardenListBeds({ path: { garden_id: garden.id } }), [garden.id, version]);

  // What's saved, and the edits on top of it. Set once both load, and again after a save.
  const [saved, setSaved] = useState<Draft | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  if (saved === null && schedule.data && beds.data) {
    const loaded = draftFrom(schedule.data, beds.data);
    setSaved(loaded);
    setDraft(loaded);
  }

  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const dirty = saved !== null && draft !== null && !same(saved, draft);

  function change(update: (current: Settings) => Settings) {
    setDraft((current) => (current ? { ...current, settings: update(current.settings) } : current));
  }
  function changeBed(bed: BedSnapshot, update: Partial<BedWatering>) {
    setDraft((current) =>
      current
        ? { ...current, beds: { ...current.beds, [bed.id]: { ...(current.beds[bed.id] ?? wateringOf(bed)), ...update } } }
        : current,
    );
  }
  function changeFlight(id: number, update: Partial<InspectionFlight>) {
    change((current) => ({
      ...current,
      flights: current.flights.map((flight) => (flight.id === id ? { ...flight, ...update } : flight)),
    }));
  }

  async function save() {
    if (!saved || !draft) return;
    setSaving(true);
    setSaveError(null);
    try {
      const changedBeds = Object.keys(draft.beds)
        .map(Number)
        .filter((id) => !same(draft.beds[id], saved.beds[id] ?? null));
      await Promise.all(changedBeds.map((id) => gardenUpdateBed({ path: { bed_id: id }, body: draft.beds[id] })));
      if (owner && !same(draft.settings, saved.settings)) {
        const { data } = await scheduleUpdateSchedule({ path: { garden_id: garden.id }, body: draft.settings });
        // Flights added here get their real ids from the backend
        const { mode, rules, fixed, flights } = data;
        const settings = { mode, rules, fixed, flights };
        setSaved({ ...draft, settings });
        setDraft({ ...draft, settings });
      } else {
        setSaved(draft);
      }
      setVersion((current) => current + 1); // the week ahead follows the new schedule
    } catch (error) {
      setSaveError(messageOf(error));
    } finally {
      setSaving(false);
    }
  }

  const loadError = schedule.error ?? beds.error;
  if (!draft || !schedule.data || !beds.data) {
    return loadError ? (
      <Alert variant="destructive">
        <AlertDescription>{loadError}</AlertDescription>
      </Alert>
    ) : (
      <div className="grid gap-4 lg:grid-cols-2">
        {Array.from({ length: 4 }, (_, index) => (
          <Skeleton key={index} className="h-48 rounded-xl" />
        ))}
      </div>
    );
  }

  const { settings } = draft;
  const list = beds.data;

  return (
    <div className="flex flex-col gap-4">
      <Alert>
        <InfoIcon />
        <AlertDescription>
          Beds water on this schedule through their Caretaker once it reports a pump, and the
          drone flies these flights whenever its bridge is connected; a flight it can&rsquo;t make
          is skipped and shows in the history.
          {!owner && " Only the garden’s owner changes when to water, the rules and the flights; you can change each bed’s watering."}
        </AlertDescription>
      </Alert>

      <div className="grid gap-4 lg:grid-cols-2 lg:items-start">
        {/* Two columns that each stack their own cards, so the Beds card, which grows with
            every bed, leaves no gap on the left. On a phone the columns dissolve into one,
            and order keeps it rules, beds, flights, calendar. */}
        <div className="contents lg:flex lg:flex-col lg:gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Watering rules</CardTitle>
              <CardDescription>
                {settings.mode === "smart"
                  ? "Each bed with auto watering on gets water when its soil drops below its threshold. Needs the soil probe."
                  : "Every bed with auto watering on gets water at the same time on the chosen days."}
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="flex flex-col gap-4">
                <div className="grid grid-cols-2 gap-2">
                  {(["smart", "fixed"] as const).map((mode) => (
                    <Button
                      key={mode}
                      type="button"
                      variant={settings.mode === mode ? "default" : "outline"}
                      disabled={!owner}
                      aria-pressed={settings.mode === mode}
                      onClick={() => change((current) => ({ ...current, mode }))}
                    >
                      {mode === "smart" ? "When soil is dry" : "At set times"}
                    </Button>
                  ))}
                </div>
                {settings.mode === "fixed" && (
                  <>
                    <div className="flex items-center gap-3">
                      <Label htmlFor="fixed-time" className="w-20 shrink-0">
                        Time
                      </Label>
                      <Input
                        id="fixed-time"
                        type="time"
                        className="w-32"
                        disabled={!owner}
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
                              disabled={!owner}
                              onClick={() =>
                                change((current) => ({
                                  ...current,
                                  fixed: {
                                    ...current.fixed,
                                    days: on
                                      ? current.fixed.days.filter((other) => other !== day)
                                      : [...current.fixed.days, day].sort(),
                                  },
                                }))
                              }
                              className={cn(
                                "size-8 rounded-md border text-xs font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50",
                                on ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted",
                              )}
                            >
                              {letter}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </>
                )}
              </div>

              <Separator />

              <div className="flex flex-col gap-4">
                <p className="text-sm text-muted-foreground">
                  Limits every watering keeps to while they&rsquo;re on, whatever started it.
                </p>
                <div className="flex flex-wrap items-center gap-3">
                  <Switch
                    id="quiet-on"
                    disabled={!owner}
                    checked={settings.rules.quiet_hours_on}
                    onCheckedChange={(quiet_hours_on) =>
                      change((current) => ({ ...current, rules: { ...current.rules, quiet_hours_on } }))
                    }
                  />
                  <Label htmlFor="quiet-on" className="w-28 shrink-0">
                    Quiet hours
                  </Label>
                  {/* Start to end wraps as one, so "to" never ends a line */}
                  <div className="flex items-center gap-3">
                    <Input
                      type="time"
                      className="w-32"
                      aria-label="Quiet hours start"
                      disabled={!owner || !settings.rules.quiet_hours_on}
                      value={settings.rules.quiet_start}
                      onChange={(event) =>
                        change((current) => ({ ...current, rules: { ...current.rules, quiet_start: event.target.value } }))
                      }
                    />
                    <span className="text-muted-foreground">to</span>
                    <Input
                      type="time"
                      className="w-32"
                      aria-label="Quiet hours end"
                      disabled={!owner || !settings.rules.quiet_hours_on}
                      value={settings.rules.quiet_end}
                      onChange={(event) =>
                        change((current) => ({ ...current, rules: { ...current.rules, quiet_end: event.target.value } }))
                      }
                    />
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <Switch
                    id="max-runs-on"
                    disabled={!owner}
                    checked={settings.rules.max_runs_on}
                    onCheckedChange={(max_runs_on) =>
                      change((current) => ({ ...current, rules: { ...current.rules, max_runs_on } }))
                    }
                  />
                  <Label htmlFor="max-runs-on" className="w-28 shrink-0">
                    Max runs a day
                  </Label>
                  <Input
                    type="number"
                    min={1}
                    max={10}
                    className="w-20"
                    aria-label="Max runs a day"
                    disabled={!owner || !settings.rules.max_runs_on}
                    value={settings.rules.max_runs_per_day}
                    onChange={(event) =>
                      change((current) => ({
                        ...current,
                        rules: { ...current.rules, max_runs_per_day: Number(event.target.value) },
                      }))
                    }
                  />
                </div>
              </div>
            </CardContent>
          </Card>

          <Card className="order-2 lg:order-none">
            <CardHeader>
              <CardTitle>Inspection flights</CardTitle>
              <CardDescription>When the drone flies to photograph the beds.</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3">
              {settings.flights.length === 0 && <p className="text-sm text-muted-foreground">No flights planned.</p>}
              {settings.flights.map((flight) => (
                <div key={flight.id} className="flex flex-wrap items-center gap-2">
                  <Switch
                    checked={flight.active}
                    disabled={!owner}
                    onCheckedChange={(active) => changeFlight(flight.id, { active })}
                    aria-label={`Flight at ${flight.time} on`}
                  />
                  <Input
                    type="time"
                    className="w-32"
                    aria-label="Flight time"
                    disabled={!owner}
                    value={flight.time}
                    onChange={(event) => changeFlight(flight.id, { time: event.target.value })}
                  />
                  <NativeSelect
                    aria-label="Flight days"
                    disabled={!owner}
                    value={flight.days}
                    onChange={(event) => changeFlight(flight.id, { days: event.target.value as InspectionFlight["days"] })}
                  >
                    <NativeSelectOption value="daily">Every day</NativeSelectOption>
                    <NativeSelectOption value="weekdays">Weekdays</NativeSelectOption>
                    <NativeSelectOption value="weekends">Weekends</NativeSelectOption>
                  </NativeSelect>
                  <NativeSelect
                    aria-label="Beds to inspect"
                    disabled={!owner}
                    value={flight.scope}
                    onChange={(event) =>
                      changeFlight(flight.id, { scope: event.target.value as InspectionFlight["scope"] })
                    }
                  >
                    <NativeSelectOption value="all">All beds</NativeSelectOption>
                    <NativeSelectOption value="flagged">Flagged beds</NativeSelectOption>
                  </NativeSelect>
                  {owner && (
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
                  )}
                </div>
              ))}
              {owner && (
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
                          // Any number not taken; the backend gives it a real id on save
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
              )}
            </CardContent>
          </Card>

          <WeekCalendar
            className="order-3 lg:order-none"
            weekStart={schedule.data.week_start}
            cells={schedule.data.week}
            beds={list}
            timeZone={garden.timezone}
          />
        </div>

        <div className="contents lg:block">
          <Card className="order-1 lg:order-none">
            <CardHeader>
              <CardTitle>Beds</CardTitle>
              <CardDescription>How dry each bed gets before it&rsquo;s watered, and for how long the pump runs.</CardDescription>
            </CardHeader>
            <CardContent>
              {list.length === 0 ? (
                <p className="text-sm text-muted-foreground">Add a bed first, on Overview or Beds.</p>
              ) : (
                <div className="flex flex-col gap-5">
                  {list.map((bed) => {
                    // A bed added since the page loaded starts from its saved values
                    const watering = draft.beds[bed.id] ?? wateringOf(bed);
                    return (
                      <div key={bed.id} className="flex flex-col gap-2">
                        <div className="flex items-center justify-between gap-4">
                          <Label htmlFor={`auto-${bed.id}`}>
                            {bed.plant_name} <span className="font-normal text-muted-foreground">Bed {bed.id}</span>
                          </Label>
                          <span className="flex items-center gap-2 text-xs text-muted-foreground">
                            Auto watering
                            <Switch
                              id={`auto-${bed.id}`}
                              checked={watering.auto_water}
                              onCheckedChange={(auto_water) => changeBed(bed, { auto_water })}
                            />
                          </span>
                        </div>
                        <SliderRow
                          label="Water below"
                          value={watering.threshold_pct}
                          shown={`${watering.threshold_pct}%`}
                          min={5}
                          max={80}
                          step={5}
                          disabled={!watering.auto_water}
                          onChange={(threshold_pct) => changeBed(bed, { threshold_pct })}
                          aria={`Watering threshold for bed ${bed.id}`}
                        />
                        <SliderRow
                          label="Run pump"
                          value={watering.water_seconds}
                          shown={`${watering.water_seconds} s`}
                          min={1}
                          max={120}
                          step={1}
                          disabled={!watering.auto_water}
                          onChange={(water_seconds) => changeBed(bed, { water_seconds })}
                          aria={`Pump run time for bed ${bed.id}`}
                        />
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>

      {/* Only while there's something to save, pinned to the bottom of the page */}
      {(dirty || saveError) && (
        <div className="sticky bottom-4 z-10 flex flex-wrap items-center gap-3 rounded-xl border bg-background/95 p-3 shadow-lg backdrop-blur">
          <span className="text-sm text-muted-foreground">{saveError ?? "You have unsaved changes."}</span>
          <div className="ml-auto flex gap-2">
            <Button
              variant="outline"
              disabled={saving}
              onClick={() => {
                setDraft(saved);
                setSaveError(null);
              }}
            >
              Discard
            </Button>
            <Button onClick={save} disabled={saving || !dirty}>
              {saving ? "Saving…" : "Save schedule"}
            </Button>
          </div>
        </div>
      )}
    </div>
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
      <span className="w-12 shrink-0 text-right whitespace-nowrap text-foreground tabular-nums">{shown}</span>
    </div>
  );
}
