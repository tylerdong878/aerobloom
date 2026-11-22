"use client";

import { PlaneIcon } from "lucide-react";

import { useNow } from "@/app/dashboard/use-fetch";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { BedSnapshot, WeekCell } from "@/lib/client";
import { cn } from "@/lib/utils";

const KIND: Record<WeekCell["kind"], string> = {
  done: "Watered",
  planned: "Planned",
  drone: "Watered after a drone inspection",
};

/**
 * This week, Monday to Sunday, one row per bed: waterings that ran (filled), ones the
 * schedule plans (outlined), and ones a drone inspection asked for. Smart mode plans from
 * soil moisture as it happens, so only set times show ahead.
 */
export function WeekCalendar({
  weekStart,
  cells,
  beds,
  timeZone,
  className,
}: {
  weekStart: string; // the Monday, in the garden's time
  cells: WeekCell[];
  beds: BedSnapshot[];
  timeZone: string;
  className?: string;
}) {
  // Dates are the garden's calendar days, so they're formatted as plain dates (in UTC)
  const days = Array.from({ length: 7 }, (_, offset) => {
    const date = new Date(`${weekStart}T00:00:00Z`);
    date.setUTCDate(date.getUTCDate() + offset);
    return date.toISOString().slice(0, 10);
  });
  const label = new Intl.DateTimeFormat([], { weekday: "short", day: "numeric", timeZone: "UTC" });
  // The garden's date today, as YYYY-MM-DD; known once mounted
  const now = useNow();
  const today = now > 0 ? new Intl.DateTimeFormat("en-CA", { timeZone }).format(now) : null;

  return (
    <Card className={className}>
      <CardHeader>
        <CardTitle>This week</CardTitle>
        <CardDescription className="flex flex-wrap gap-x-4 gap-y-1">
          <Legend kind="done" /> <Legend kind="planned" /> <Legend kind="drone" />
        </CardDescription>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <table className="w-full min-w-md table-fixed text-xs">
          <thead>
            <tr className="text-muted-foreground">
              <th className="w-24 pb-2 text-left font-normal">Bed</th>
              {days.map((day) => (
                <th
                  key={day}
                  className={cn("pb-2 text-center font-normal", day === today && "font-medium text-foreground")}
                  aria-current={day === today ? "date" : undefined}
                >
                  {label.format(new Date(`${day}T00:00:00Z`))}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {beds.map((bed) => (
              <tr key={bed.id} className="border-t">
                <th scope="row" className="truncate py-2 pr-2 text-left font-normal">
                  {bed.plant_name}
                </th>
                {days.map((day) => {
                  const here = cells.filter((cell) => cell.bed_id === bed.id && cell.date === day);
                  return (
                    <td key={day} className={cn("py-2 align-top", day === today && "bg-muted/50")}>
                      <div className="flex flex-col items-center gap-1">
                        {here.map((cell, index) => (
                          <span
                            key={index}
                            className="flex items-center gap-1 tabular-nums"
                            title={`${KIND[cell.kind]} at ${cell.time}`}
                          >
                            <Mark kind={cell.kind} />
                            {cell.time}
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
        {beds.length === 0 && <p className="text-sm text-muted-foreground">No beds yet.</p>}
      </CardContent>
    </Card>
  );
}

function Mark({ kind }: { kind: WeekCell["kind"] }) {
  if (kind === "drone") return <PlaneIcon className="size-3 text-foreground" aria-hidden />;
  return (
    <span
      aria-hidden
      className={cn(
        "size-2 rounded-full border border-foreground",
        kind === "done" ? "bg-foreground" : "bg-transparent",
      )}
    />
  );
}

function Legend({ kind }: { kind: WeekCell["kind"] }) {
  return (
    <span className="flex items-center gap-1.5">
      <Mark kind={kind} />
      {KIND[kind]}
    </span>
  );
}
