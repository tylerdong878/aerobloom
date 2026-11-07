"use client";

import { PlusIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";

import { Panel } from "@/components/common";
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
import { NativeSelect } from "@/components/ui/native-select";
import { Switch } from "@/components/ui/switch";
import { fmtWeekday, isoDay } from "@/lib/format";
import type { BedSnapshot, InspectionFlight, Schedule, WeekCell } from "@/lib/types";
import { cn } from "@/lib/utils";

const CELL: Record<WeekCell["kind"], string> = {
  done: "bg-olive text-surface",
  planned: "border-2 border-dashed border-olive text-ink",
  drone: "bg-watch text-ink",
};

export function WeekGrid({ schedule, beds, today }: { schedule: Schedule; beds: BedSnapshot[]; today: string }) {
  const start = new Date(`${schedule.week_start}T12:00:00`);
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(start);
    d.setDate(start.getDate() + i);
    return isoDay(d);
  });

  return (
    <Panel
      title="This week"
      headerClassName="mb-3.5"
      action={
        <div className="flex flex-wrap gap-4 text-[13px] text-ink-muted">
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="size-3 rounded-[3px] bg-olive" />
            Done
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="size-3 rounded-[3px] border-2 border-dashed border-olive" />
            Planned
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="size-3 rounded-[3px] bg-watch" />
            Triggered by drone
          </span>
        </div>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] border-separate border-spacing-1.5 text-[13px]">
          <thead>
            <tr>
              <th className="w-[140px]">
                <span className="sr-only">Bed</span>
              </th>
              {days.map((day) => (
                <th
                  key={day}
                  scope="col"
                  className={cn("p-1.5 text-left", day === today ? "font-bold text-ink" : "font-semibold text-ink-muted")}
                >
                  {fmtWeekday(`${day}T12:00:00`)}
                  {day === today && " · today"}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {beds.map((bed) => (
              <tr key={bed.id}>
                <th scope="row" className="px-1.5 py-2.5 text-left font-semibold whitespace-nowrap">
                  Bed {bed.id} · {bed.crop}
                </th>
                {days.map((day) => {
                  const cells = schedule.week.filter((c) => c.bed_id === bed.id && c.date === day);
                  return (
                    <td key={day} className="h-11 rounded-lg bg-bg p-1 align-middle">
                      <div className="flex flex-col gap-1">
                        {cells.map((c, i) => (
                          <span
                            key={i}
                            className={cn("block rounded-md px-2 py-1.5 font-mono text-xs", CELL[c.kind])}
                            title={c.kind === "planned" ? "Planned" : c.kind === "drone" ? "Triggered by drone" : "Done"}
                          >
                            {c.time}
                          </span>
                        ))}
                      </div>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {schedule.mode === "smart" && beds.some((b) => !b.auto_water) && (
        <p className="mt-3 text-[13px] text-ink-muted">
          Auto watering is off for{" "}
          {beds
            .filter((b) => !b.auto_water)
            .map((b) => `Bed ${b.id}`)
            .join(", ")}
          , so nothing is planned there. Turn it on from the bed&apos;s page.
        </p>
      )}
    </Panel>
  );
}

const WEEKDAYS = [1, 2, 3, 4, 5, 6, 0];
const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function RuleList({
  schedule,
  onChange,
  saving,
}: {
  schedule: Schedule;
  onChange: (patch: Partial<Pick<Schedule, "rules" | "fixed">>) => void;
  saving: boolean;
}) {
  const { rules, fixed } = schedule;
  const row = "flex items-center justify-between gap-3 border-b border-sand py-3 text-sm last:border-b-0";
  return (
    <Panel title="Rules" className="flex-[1_1_420px]" headerClassName="mb-1">
      <ul>
        {schedule.mode === "smart" ? (
          <li className={row}>
            <span>Water a bed when soil moisture is under its threshold</span>
            <span className="font-semibold">Per bed</span>
          </li>
        ) : (
          <li className={cn(row, "flex-wrap")}>
            <label htmlFor="fixed-time">Water every bed at</label>
            <div className="flex flex-wrap items-center gap-2">
              <Input
                id="fixed-time"
                type="time"
                value={fixed.time}
                disabled={saving}
                onChange={(e) => e.target.value && onChange({ fixed: { ...fixed, time: e.target.value } })}
                className="h-10 w-[120px] rounded-btn bg-white font-mono"
              />
              <div role="group" aria-label="Watering days" className="flex flex-wrap gap-1">
                {WEEKDAYS.map((d) => {
                  const on = fixed.days.includes(d);
                  return (
                    <button
                      key={d}
                      type="button"
                      aria-pressed={on}
                      disabled={saving}
                      onClick={() =>
                        onChange({ fixed: { ...fixed, days: on ? fixed.days.filter((x) => x !== d) : [...fixed.days, d] } })
                      }
                      className={cn(
                        "min-h-10 min-w-11 rounded-lg border px-2 text-xs font-semibold outline-none focus-visible:ring-3 focus-visible:ring-ring/40",
                        on ? "border-olive bg-olive text-surface" : "border-line-strong bg-surface text-ink-muted",
                      )}
                    >
                      {DAY_NAMES[d]}
                    </button>
                  );
                })}
              </div>
            </div>
          </li>
        )}
        <li className={row}>
          <span id="drone-flag">
            Water right away when the drone flags stress above {rules.drone_flag_stress.toFixed(1)}
          </span>
          <Switch
            size="lg"
            aria-labelledby="drone-flag"
            checked={rules.drone_flag_watering}
            disabled={saving}
            onCheckedChange={(checked) => onChange({ rules: { ...rules, drone_flag_watering: checked } })}
            className="data-checked:bg-ok data-unchecked:bg-line-strong"
          />
        </li>
        <li className={row}>
          <span>Quiet hours, no pumping</span>
          <span className="font-mono font-semibold">
            {rules.quiet_start} to {rules.quiet_end}
          </span>
        </li>
        <li className={row}>
          <span>Max runs per bed per day</span>
          <span className="font-semibold">{rules.max_runs_per_day}</span>
        </li>
      </ul>
    </Panel>
  );
}

const DAYS_LABEL: Record<InspectionFlight["days"], string> = {
  daily: "every day",
  weekdays: "weekdays",
  weekends: "weekends",
};

export function FlightList({
  flights,
  onChange,
  saving,
}: {
  flights: InspectionFlight[];
  onChange: (flights: InspectionFlight[]) => void;
  saving: boolean;
}) {
  const sorted = [...flights].sort((a, b) => a.time.localeCompare(b.time));
  return (
    <Panel
      title="Inspection flights"
      className="flex-[1_1_420px]"
      headerClassName="mb-1"
      action={<AddFlight disabled={saving} onAdd={(f) => onChange([...flights, { ...f, id: Math.max(0, ...flights.map((x) => x.id)) + 1 }])} />}
    >
      {sorted.length === 0 ? (
        <p className="py-3 text-sm text-ink-muted">No inspection flights. Add one to have the drone check the beds on a schedule.</p>
      ) : (
        <ul>
          {sorted.map((flight) => (
            <li key={flight.id} className="flex items-center justify-between gap-3 border-b border-sand py-2.5 text-sm last:border-b-0">
              <span id={`flight-${flight.id}`} className={cn(!flight.active && "text-ink-muted")}>
                <span className="font-mono font-medium text-ink">{flight.time}</span> · {DAYS_LABEL[flight.days]} ·{" "}
                {flight.scope === "all" ? "all beds" : "flagged beds only"}
              </span>
              <span className="flex items-center gap-2">
                <span className={cn("w-12 text-right text-[13px] font-semibold", flight.active ? "text-ok-text" : "text-ink-muted")}>
                  {flight.active ? "Active" : "Off"}
                </span>
                <Switch
                  aria-labelledby={`flight-${flight.id}`}
                  aria-label="Active"
                  checked={flight.active}
                  disabled={saving}
                  onCheckedChange={(active) => onChange(flights.map((f) => (f.id === flight.id ? { ...f, active } : f)))}
                  className="data-checked:bg-ok"
                />
                <Button
                  variant="ghost"
                  size="icon-lg"
                  aria-label={`Remove the ${flight.time} flight`}
                  disabled={saving}
                  onClick={() => onChange(flights.filter((f) => f.id !== flight.id))}
                  className="size-10 text-ink-muted hover:text-alert-text"
                >
                  <Trash2Icon aria-hidden />
                </Button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function AddFlight({ onAdd, disabled }: { onAdd: (flight: Omit<InspectionFlight, "id">) => void; disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const [time, setTime] = useState("12:00");
  const [days, setDays] = useState<InspectionFlight["days"]>("daily");
  const [scope, setScope] = useState<InspectionFlight["scope"]>("all");
  const field = "w-full [&_select]:h-11 [&_select]:rounded-btn [&_select]:bg-white [&_select]:text-[15px]";

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" size="touch-sm" disabled={disabled} />}>
        <PlusIcon aria-hidden />
        Add flight
      </DialogTrigger>
      <DialogContent className="gap-5 p-5 sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="text-lg font-bold">Add an inspection flight</DialogTitle>
          <DialogDescription className="text-sm text-ink-muted">
            The drone takes off at this time and inspects the beds you choose.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="flight-time" className="text-sm font-semibold">Time</label>
            <Input id="flight-time" type="time" value={time} onChange={(e) => setTime(e.target.value)} className="h-11 rounded-btn bg-white font-mono" />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="flight-days" className="text-sm font-semibold">Days</label>
            <NativeSelect id="flight-days" className={field} value={days} onChange={(e) => setDays(e.target.value as InspectionFlight["days"])}>
              <option value="daily">Every day</option>
              <option value="weekdays">Weekdays</option>
              <option value="weekends">Weekends</option>
            </NativeSelect>
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="flight-scope" className="text-sm font-semibold">Beds</label>
            <NativeSelect id="flight-scope" className={field} value={scope} onChange={(e) => setScope(e.target.value as InspectionFlight["scope"])}>
              <option value="all">All beds</option>
              <option value="flagged">Flagged only</option>
            </NativeSelect>
          </div>
        </div>
        <DialogFooter className="-mx-5 -mb-5 bg-bg p-4">
          <Button variant="outline" size="touch" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            size="touch"
            disabled={!time}
            onClick={() => {
              onAdd({ time, days, scope, active: true });
              setOpen(false);
            }}
          >
            Add flight
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
