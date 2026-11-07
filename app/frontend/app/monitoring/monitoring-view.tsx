"use client";

import { useEffect, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  monitoringLatestReading,
  type Reading,
  type StoredReading,
} from "@/lib/client";

// The ESP32 sends a reading every 5 seconds, so poll at the same rate.
const POLL_INTERVAL_MS = 5000;
// A reading older than this means the ESP32 has probably stopped sending.
const STALE_AFTER_MS = 30000;

const AIR: [label: string, key: keyof Reading, unit: string][] = [
  ["Air temperature", "air_temperature_c", "°C"],
  ["Air humidity", "air_humidity_percent", "%"],
  ["Air pressure", "air_pressure_hpa", "hPa"],
];

const SPECTRUM: [label: string, key: keyof Reading][] = [
  ["415nm", "light_415nm"],
  ["445nm", "light_445nm"],
  ["480nm", "light_480nm"],
  ["515nm", "light_515nm"],
  ["555nm", "light_555nm"],
  ["590nm", "light_590nm"],
  ["630nm", "light_630nm"],
  ["680nm", "light_680nm"],
  ["Clear", "light_clear"],
  ["NIR", "light_nir"],
];

export function MonitoringView() {
  // undefined until the first response arrives; null when the ESP32 hasn't sent anything yet
  const [latest, setLatest] = useState<StoredReading | null | undefined>();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      const { data, error } = await monitoringLatestReading({
        cache: "no-store",
      });
      if (cancelled) return;
      if (error || data === undefined) {
        setError("Can't reach the backend. Is it running?");
        return;
      }
      setLatest(data);
      setError(null);
    }

    poll();
    const timer = setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold">Monitoring</h1>
        <p className="text-sm text-muted-foreground">{status(latest)}</p>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {latest && <Readings reading={latest.reading} />}
    </div>
  );
}

function Readings({ reading }: { reading: Reading }) {
  const counts = SPECTRUM.map(([, key]) => Number(reading[key]));
  const max = Math.max(1, ...counts);

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-3">
        {AIR.map(([label, key, unit]) => (
          <Card key={key}>
            <CardHeader>
              <CardDescription>{label}</CardDescription>
              <CardTitle className="text-2xl tabular-nums">
                {Number(reading[key]).toFixed(1)} {unit}
              </CardTitle>
            </CardHeader>
          </Card>
        ))}
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Light spectrum</CardTitle>
          <CardDescription>AS7341, raw sensor counts</CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          {SPECTRUM.map(([label], index) => (
            <div
              key={label}
              className="grid grid-cols-[3.5rem_1fr_4rem] items-center gap-3 text-sm"
            >
              <span>{label}</span>
              <div className="h-3 overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full bg-primary"
                  style={{ width: `${(counts[index] / max) * 100}%` }}
                />
              </div>
              <span className="text-right tabular-nums">{counts[index]}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </>
  );
}

function status(latest: StoredReading | null | undefined) {
  if (latest === undefined) return "Connecting…";
  if (latest === null) return "Waiting for the ESP32 to send a reading…";
  const received = new Date(latest.received_at);
  const stale = Date.now() - received.getTime() > STALE_AFTER_MS;
  return `${stale ? "Last reading (stale)" : "Latest reading"} from ${latest.reading.device_id}, ${received.toLocaleString()}`;
}
