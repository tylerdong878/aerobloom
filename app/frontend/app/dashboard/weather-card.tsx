"use client";

import {
  CloudDrizzleIcon,
  CloudFogIcon,
  CloudIcon,
  CloudLightningIcon,
  CloudRainIcon,
  CloudSnowIcon,
  CloudSunIcon,
  type LucideIcon,
  SunIcon,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import { useFetch } from "./use-fetch";

// Gardens don't have a location yet, so the forecast is for one fixed spot: Northeastern, Boston.
const PLACE = "Boston";
const LATITUDE = 42.34;
const LONGITUDE = -71.09;
const DAYS = 7;
// Open-Meteo updates its forecast about every 15 minutes
const REFRESH_MS = 15 * 60_000;

const URL =
  "https://api.open-meteo.com/v1/forecast" +
  `?latitude=${LATITUDE}&longitude=${LONGITUDE}` +
  "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m" +
  "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max,sunrise,sunset" +
  `&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=auto&forecast_days=${DAYS}`;

type Forecast = {
  current: {
    temperature_2m: number;
    apparent_temperature: number;
    relative_humidity_2m: number;
    weather_code: number;
    wind_speed_10m: number;
  };
  daily: {
    time: string[];
    weather_code: number[];
    temperature_2m_max: number[];
    temperature_2m_min: number[];
    precipitation_probability_max: (number | null)[];
    uv_index_max: (number | null)[];
    // The garden's local time, such as "2026-12-04T06:59"
    sunrise: string[];
    sunset: string[];
  };
};

async function loadForecast() {
  const response = await fetch(URL);
  if (!response.ok) throw new Error("Couldn't load the weather");
  return { data: (await response.json()) as Forecast };
}

/** The weather outside, from Open-Meteo: now, today's details, and the week ahead with each day's high, low and chance of rain. */
export function WeatherCard() {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setTick((current) => current + 1), REFRESH_MS);
    return () => clearInterval(timer);
  }, []);
  const forecast = useFetch(loadForecast, [tick]);

  const data = forecast.data;
  const sky = data ? skyOf(data.current.weather_code) : null;

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Weather</CardTitle>
        <CardDescription>{PLACE}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-4">
        {data && sky ? (
          <>
            <div className="flex items-center gap-3">
              <sky.Icon className="size-7 shrink-0 text-muted-foreground" aria-hidden />
              <span className="text-3xl font-semibold tabular-nums">
                {Math.round(data.current.temperature_2m)}°F
              </span>
              <span className="truncate">{sky.label}</span>
            </div>
            <dl className="grid grid-cols-3 gap-x-4 gap-y-3">
              <Stat label="Feels like" value={`${Math.round(data.current.apparent_temperature)}°`} />
              <Stat label="Humidity" value={`${Math.round(data.current.relative_humidity_2m)}%`} />
              <Stat label="UV" value={data.daily.uv_index_max[0] != null ? data.daily.uv_index_max[0].toFixed(0) : "–"} />
              <Stat label="Sunrise" value={clockOf(data.daily.sunrise[0])} />
              <Stat label="Sunset" value={clockOf(data.daily.sunset[0])} />
              <Stat label="Wind" value={`${Math.round(data.current.wind_speed_10m)} mph`} />
            </dl>
            {/* The week as a strip of days along the bottom, however tall the bed beside it makes the card */}
            <ul className="mt-auto grid grid-cols-7 gap-1 border-t pt-3 text-center text-xs tabular-nums">
              {data.daily.time.map((day, index) => {
                const daySky = skyOf(data.daily.weather_code[index]);
                const rain = data.daily.precipitation_probability_max[index];
                return (
                  <li key={day} className="flex min-w-0 flex-col items-center gap-1">
                    <span className={cn(index > 0 && "text-muted-foreground")}>
                      {index === 0 ? "Today" : weekday(day)}
                    </span>
                    <daySky.Icon className="size-4 text-muted-foreground" aria-label={daySky.label} />
                    <span className="font-medium">{Math.round(data.daily.temperature_2m_max[index])}°</span>
                    <span className="text-muted-foreground">
                      {Math.round(data.daily.temperature_2m_min[index])}°
                    </span>
                    {/* Kept as a blank line on dry days, so the days line up */}
                    <span className="text-[10px] text-sky-600 dark:text-sky-400">
                      {rain != null && rain >= 20 ? `${rain}%` : "\u00a0"}
                    </span>
                  </li>
                );
              })}
            </ul>
          </>
        ) : (
          <span className="text-muted-foreground">{forecast.error ?? "Loading the weather…"}</span>
        )}
      </CardContent>
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex min-w-0 flex-col">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums">{value}</dd>
    </div>
  );
}

/** "6:59 AM" for "2026-12-04T06:59", read as the garden's time whatever the browser's timezone. */
function clockOf(local: string) {
  const [hours, minutes] = local.slice(11, 16).split(":").map(Number);
  return new Date(2000, 0, 1, hours, minutes).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

/** "Mon" for "2026-12-07", in the garden's own calendar rather than UTC. */
function weekday(day: string) {
  return new Date(`${day}T00:00`).toLocaleDateString([], { weekday: "short" });
}

// WMO weather codes, as Open-Meteo reports them
function skyOf(code: number): { label: string; Icon: LucideIcon } {
  if (code === 0) return { label: "Clear", Icon: SunIcon };
  if (code <= 2) return { label: "Partly cloudy", Icon: CloudSunIcon };
  if (code === 3) return { label: "Overcast", Icon: CloudIcon };
  if (code <= 48) return { label: "Fog", Icon: CloudFogIcon };
  if (code <= 57) return { label: "Drizzle", Icon: CloudDrizzleIcon };
  if (code <= 67) return { label: "Rain", Icon: CloudRainIcon };
  if (code <= 77) return { label: "Snow", Icon: CloudSnowIcon };
  if (code <= 82) return { label: "Showers", Icon: CloudRainIcon };
  if (code <= 86) return { label: "Snow showers", Icon: CloudSnowIcon };
  return { label: "Thunderstorm", Icon: CloudLightningIcon };
}
