"use client";

import { CalendarClockIcon, ChevronRightIcon } from "lucide-react";
import Link from "next/link";

import { useSession } from "@/components/session-provider";
import { Button } from "@/components/ui/button";
import { gardenSummary, type Schedule, scheduleGetSchedule } from "@/lib/client";

import { useFetch } from "./use-fetch";

// 0 is Sunday, as the backend stores it
const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** The garden's schedule in a line, opening the Schedule page. */
export function ScheduleSummary() {
  const { garden } = useSession();
  const schedule = useFetch(() => scheduleGetSchedule({ path: { garden_id: garden.id } }), [garden.id]);
  const summary = useFetch(() => gardenSummary({ path: { garden_id: garden.id } }), [garden.id]);

  const watering = schedule.data ? describeWatering(schedule.data) : null;
  const next = summary.data?.next_flight;
  const flight = summary.data
    ? next
      ? `next flight ${new Intl.DateTimeFormat([], {
          weekday: "short",
          hour: "2-digit",
          minute: "2-digit",
          hourCycle: "h23",
          timeZone: garden.timezone,
        }).format(new Date(next.at))}`
      : "no flights planned"
    : null;

  return (
    <Button
      size="lg"
      variant="outline"
      className="h-11 justify-start"
      render={<Link href="/schedule" />}
      nativeButton={false}
    >
      <CalendarClockIcon />
      <span className="min-w-0 truncate">
        {watering && flight ? `${watering} · ${flight}` : "Schedule"}
      </span>
      <ChevronRightIcon className="ml-auto text-muted-foreground" />
    </Button>
  );
}

function describeWatering({ mode, fixed }: Schedule) {
  if (mode === "smart") return "Waters when soil is dry";
  const days =
    fixed.days.length === 7
      ? "daily"
      : fixed.days.length === 0
        ? "no days set"
        : fixed.days.map((day) => DAY_NAMES[day]).join(", ");
  return `Waters at ${fixed.time}, ${days}`;
}
