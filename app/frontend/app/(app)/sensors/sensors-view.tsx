"use client";

import { ChartSplineIcon } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { messageOf, useFetch } from "@/app/dashboard/use-fetch";
import { airReadingValid, fahrenheit, sensorStatus } from "@/app/dashboard/status";
import { useSession } from "@/components/session-provider";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { monitoringReadingHistory } from "@/lib/client";
import { useLatestReading } from "@/lib/use-latest-reading";
import { cn } from "@/lib/utils";

import { type HistoryRange, RANGES, timeFormat, toRows } from "./history";
import { HistoryChart } from "./history-chart";
import { HistoryTable } from "./history-table";
import { SpectrumHeatmap } from "./spectrum-heatmap";

// Often enough to keep the newest stretch current: the hour's are a minute long, the
// others 5 minutes or more.
const refreshMs = (range: HistoryRange) => (range === "1h" ? 15_000 : 60_000);

/** The Caretaker's air and light: the latest reading, and how they changed over a range. */
export function SensorsView() {
  const { garden } = useSession();
  const sensors = useLatestReading(garden.id);
  const [range, setRange] = useState<HistoryRange>("1h");

  const [refreshes, setRefreshes] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setRefreshes((count) => count + 1), refreshMs(range));
    return () => clearInterval(timer);
  }, [range]);

  const history = useFetch(
    () => monitoringReadingHistory({ path: { garden_id: garden.id }, query: { range } }),
    [garden.id, range, refreshes],
  );
  // While another range loads, keep showing the last one rather than flashing empty.
  const shown = history.data;
  // Kept between renders (the live reading re-renders every few seconds), so the charts'
  // date labels are worked out once per load
  const rows = useMemo(() => (shown ? toRows(shown) : []), [shown]);
  const time = useMemo(
    () => (shown ? timeFormat(shown.range, shown.bucket_seconds, garden.timezone) : null),
    [shown, garden.timezone],
  );
  const hasReadings = rows.some((row) => row.readings > 0);

  const reading = sensors.latest?.reading;
  const air = reading && airReadingValid(reading) ? reading : null;
  const live = sensorStatus(sensors);
  const rangeLabel = RANGES.find((option) => option.value === range)!;

  return (
    <div className="flex flex-col gap-4">
      {/* One row of controls, above everything it scopes */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <ToggleGroup
          variant="outline"
          size="sm"
          value={[range]}
          onValueChange={(value: string[]) => value[0] && setRange(value[0] as HistoryRange)}
          aria-label="Time range"
        >
          {RANGES.map((option) => (
            <ToggleGroupItem key={option.value} value={option.value} className="px-3">
              {option.label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <span className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <span className={cn("size-2 rounded-full", live.dot)} />
          {live.label}
        </span>
      </div>

      {(history.error ?? sensors.error) && (
        <Alert variant="destructive">
          <AlertDescription>{messageOf(history.error ?? sensors.error)}</AlertDescription>
        </Alert>
      )}

      {!shown || !time ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {Array.from({ length: 4 }, (_, index) => (
            <Skeleton key={index} className="h-64 rounded-xl" />
          ))}
        </div>
      ) : !hasReadings ? (
        <Empty className="border">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <ChartSplineIcon />
            </EmptyMedia>
            <EmptyTitle>No readings in {rangeLabel.long}</EmptyTitle>
            <EmptyDescription>
              {sensors.latest
                ? `The last one arrived ${new Date(sensors.latest.received_at).toLocaleString([], {
                    month: "short",
                    day: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                    hourCycle: "h23",
                    timeZone: garden.timezone,
                  })}. Try a longer range.`
                : "Readings show up here once a Caretaker paired with this garden starts sending."}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <HistoryChart
              title="Air temperature"
              rows={rows}
              value="temperature_f"
              band="temperatureBand"
              unit=" °F"
              digits={1}
              latest={air ? fahrenheit(air.air_temperature_c) : null}
              time={time}
            />
            <HistoryChart
              title="Humidity"
              rows={rows}
              value="humidity_percent"
              band="humidityBand"
              unit="%"
              digits={0}
              latest={air?.air_humidity_percent ?? null}
              time={time}
            />
            <HistoryChart
              title="Air pressure"
              rows={rows}
              value="pressure_hpa"
              unit=" hPa"
              digits={1}
              latest={air?.air_pressure_hpa ?? null}
              time={time}
            />
            <HistoryChart
              title="Light (clear channel, raw counts)"
              rows={rows}
              value="light_clear"
              unit=""
              digits={0}
              latest={reading?.light_clear ?? null}
              time={time}
              zeroBased
            />
          </div>
          <SpectrumHeatmap rows={rows} channelsNm={shown.channels_nm} time={time} />
          <HistoryTable rows={rows} time={time} />
        </>
      )}
    </div>
  );
}
