"use client";

import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { Reading } from "@/lib/client";
import { useLatestReading, type LatestReading } from "@/lib/use-latest-reading";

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
  const reading = useLatestReading();
  const { latest, error } = reading;

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-2xl font-semibold">Monitoring</h1>
        <p className="text-sm text-muted-foreground">{status(reading)}</p>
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

function status({ latest, stale }: LatestReading) {
  if (latest === undefined) return "Connecting…";
  if (latest === null) return "Waiting for the ESP32 to send a reading…";
  const received = new Date(latest.received_at);
  return `${stale ? "Last reading (stale)" : "Latest reading"} from ${latest.reading.device_id}, ${received.toLocaleString()}`;
}
