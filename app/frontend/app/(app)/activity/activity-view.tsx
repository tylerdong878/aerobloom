"use client";

import { ActivityIcon, DownloadIcon } from "lucide-react";
import { useState } from "react";

import { eventDot } from "@/app/dashboard/status";
import { messageOf, useFetch } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  activityExportEvents,
  activityListEvents,
  gardenListBeds,
  type HistoryEvent,
} from "@/lib/client";
import { cn } from "@/lib/utils";

type EventType = HistoryEvent["type"];

const TYPES: { value: EventType; label: string }[] = [
  { value: "inspect", label: "Inspections" },
  { value: "water", label: "Watering" },
  { value: "flight", label: "Flights" },
  { value: "alert", label: "Alerts" },
];
const TYPE_NAME: Record<EventType, string> = {
  inspect: "Inspection",
  water: "Watering",
  flight: "Flight",
  alert: "Alert",
};

const PAGE_SIZE = 50;

type Filters = { type: EventType | null; bed: number | null };

/** The garden's whole history, newest first, filtered by type and bed, with a CSV download. */
export function ActivityView() {
  const { garden } = useSession();
  const beds = useFetch(() => gardenListBeds({ path: { garden_id: garden.id } }), [garden.id]);
  const [filters, setFilters] = useState<Filters>({ type: null, bed: null });
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  async function download() {
    setDownloading(true);
    setDownloadError(null);
    try {
      const { data } = await activityExportEvents({
        path: { garden_id: garden.id },
        query: { type: filters.type, bed: filters.bed },
        parseAs: "blob",
      });
      const url = URL.createObjectURL(data as Blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = fileName(filters);
      link.click();
      // Not straight away: some browsers only start reading the file after click() returns
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
    } catch (error) {
      setDownloadError(messageOf(error));
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <NativeSelect
          aria-label="Type of event"
          value={filters.type ?? ""}
          onChange={(event) =>
            setFilters((current) => ({ ...current, type: (event.target.value || null) as EventType | null }))
          }
        >
          <NativeSelectOption value="">Everything</NativeSelectOption>
          {TYPES.map((type) => (
            <NativeSelectOption key={type.value} value={type.value}>
              {type.label}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <NativeSelect
          aria-label="Bed"
          value={filters.bed ?? ""}
          onChange={(event) =>
            setFilters((current) => ({ ...current, bed: event.target.value ? Number(event.target.value) : null }))
          }
        >
          <NativeSelectOption value="">All beds</NativeSelectOption>
          {beds.data?.map((bed) => (
            <NativeSelectOption key={bed.id} value={bed.id}>
              Bed {bed.id}: {bed.plant_name}
            </NativeSelectOption>
          ))}
        </NativeSelect>
        <Button variant="outline" className="ml-auto" onClick={download} disabled={downloading}>
          <DownloadIcon />
          {downloading ? "Preparing…" : "Download CSV"}
        </Button>
      </div>
      {downloadError && (
        <Alert variant="destructive">
          <AlertDescription>{downloadError}</AlertDescription>
        </Alert>
      )}
      {/* A new filter starts the list over from the newest */}
      <EventList key={`${filters.type}-${filters.bed}`} filters={filters} timeZone={garden.timezone} />
    </div>
  );
}

function EventList({ filters, timeZone }: { filters: Filters; timeZone: string }) {
  const { garden } = useSession();
  // Pages after the first, added by "Show more"
  const [more, setMore] = useState<HistoryEvent[]>([]);
  const [cursor, setCursor] = useState<string | null | undefined>(undefined);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const first = useFetch(
    () =>
      activityListEvents({
        path: { garden_id: garden.id },
        query: { type: filters.type, bed: filters.bed, limit: PAGE_SIZE },
      }),
    [garden.id, filters.type, filters.bed],
  );
  const next = cursor === undefined ? first.data?.next_cursor : cursor;

  async function showMore() {
    if (!next) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const { data } = await activityListEvents({
        path: { garden_id: garden.id },
        query: { type: filters.type, bed: filters.bed, limit: PAGE_SIZE, cursor: next },
      });
      setMore((current) => [...current, ...data.items]);
      setCursor(data.next_cursor);
    } catch (error) {
      setMoreError(messageOf(error));
    } finally {
      setLoadingMore(false);
    }
  }

  if (!first.data) {
    return first.error ? (
      <Alert variant="destructive">
        <AlertDescription>{first.error}</AlertDescription>
      </Alert>
    ) : (
      <Skeleton className="h-96 rounded-xl" />
    );
  }

  const events = [...first.data.items, ...more];
  if (events.length === 0) {
    const filtered = filters.type !== null || filters.bed !== null;
    return (
      <Empty className="rounded-xl border">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <ActivityIcon />
          </EmptyMedia>
          <EmptyTitle>{filtered ? "Nothing matches" : "No activity yet"}</EmptyTitle>
          <EmptyDescription>
            {filtered
              ? "Nothing of this kind has happened yet. Try another type or bed."
              : "Inspections, watering, flights and alerts show here as they happen."}
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    );
  }

  return (
    <Card className="py-0">
      <CardContent className="px-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="pl-4">When</TableHead>
              <TableHead>What</TableHead>
              <TableHead>Bed</TableHead>
              <TableHead>Detail</TableHead>
              <TableHead className="pr-4">Result</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {events.map((event) => (
              <TableRow key={event.id}>
                <TableCell className="pl-4 whitespace-nowrap tabular-nums">
                  <time dateTime={event.ts}>{when(event.ts, timeZone)}</time>
                </TableCell>
                <TableCell className="whitespace-nowrap">
                  <span className="flex items-center gap-2">
                    <span className={cn("size-2 shrink-0 rounded-full", eventDot(event))} />
                    {TYPE_NAME[event.type]}
                  </span>
                </TableCell>
                <TableCell className="whitespace-nowrap">
                  {event.bed_id !== null ? `Bed ${event.bed_id}` : "Garden"}
                </TableCell>
                <TableCell className="min-w-48 whitespace-normal">{event.detail}</TableCell>
                <TableCell className="min-w-32 pr-4 whitespace-normal">{event.result}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {(next || moreError) && (
          <div className="flex items-center justify-center gap-3 border-t p-3">
            {moreError && <span className="text-sm text-destructive">{moreError}</span>}
            {next && (
              <Button variant="outline" size="sm" onClick={showMore} disabled={loadingMore}>
                {loadingMore ? "Loading…" : "Show more"}
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/** In the garden's time zone, as schedules are: "Nov 22, 2026, 09:10". */
function when(iso: string, timeZone: string) {
  return new Date(iso).toLocaleString([], {
    timeZone,
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

/** As the backend names it, such as aerobloom-bed-3-water-events.csv. */
function fileName({ type, bed }: Filters) {
  return ["aerobloom", ...(bed ? [`bed-${bed}`] : []), type ?? "all", "events"].join("-") + ".csv";
}
