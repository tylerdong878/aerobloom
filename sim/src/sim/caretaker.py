"""Simulated Caretakers for the sim garden: weather, soil and pumps, posted to the dashboard
backend exactly like the real ESP32 (monitoring/firmware), so the watering loop runs with
no hardware.

    python3 -m sim.caretaker                                 # from sim/src
    python3 -m sim.caretaker --backend http://192.168.1.20:8000

One Caretaker per sim bed, device caretaker_bed_<n> (app/backend/sim_garden.py links
them to the beds), each sending the real one's BME280 and AS7341 readings plus a soil
probe, light in lux and `pump: true`; a reply with water_seconds runs its pump. Simulated
time runs at the speed set in the dashboard's Simulation panel, which also sets the
weather, a temperature offset and jumps to a season. The weather follows a Boston-like
year; soil dries with heat, sun and dry air, and gets wet with rain and watering.
Standard library only.
"""

import argparse
import json
import math
import random
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from . import world

LATITUDE = 42.4
POST_EVERY = 2.0  # real seconds between one Caretaker's readings
STATE_EVERY = 1.0  # real seconds between reports to the Simulation panel
MAX_STEP_H = 0.25  # soil is integrated in steps no longer than this, simulated hours
CROP_FACTOR = {"tomato": 1.15, "lettuce": 0.9, "flower": 0.8, "basil": 1.0}
WEATHER = {  # temperature shift, chance of a rainy day, humidity shift
    "normal": (0.0, 0.3, 0.0),
    "rainy": (-2.0, 0.75, 8.0),
    "drought": (3.0, 0.0, -20.0),
    "heatwave": (9.0, 0.05, -15.0),
}
SEASON_START = {"spring": (4, 15), "summer": (7, 15), "autumn": (10, 15), "winter": (1, 15)}
PERCENT_PER_MM = 0.7  # soil moisture per mm of water in a ~30 cm raised bed
FIELD_CAPACITY = 45.0  # wetter than this drains away within hours
PUMP_PERCENT_PER_S = 0.6  # a 40 s run adds about 24 %
# AS7341 channel response to daylight, raw counts per lux at the firmware's gain
SPECTRUM = [("415nm", 0.35), ("445nm", 0.55), ("480nm", 0.7), ("515nm", 0.8), ("555nm", 0.85),
            ("590nm", 0.8), ("630nm", 0.75), ("680nm", 0.6), ("clear", 1.0), ("nir", 0.5)]


def season(when):
    return ("winter", "winter", "spring", "spring", "spring", "summer", "summer", "summer",
            "autumn", "autumn", "autumn", "winter")[when.month - 1]


class Weather:
    def __init__(self):
        self.mode, self.offset = "normal", 0.0

    def _days(self, when):
        return when.toordinal() + (when.hour + when.minute / 60) / 24

    def rain_event(self, day):
        """(start hour, hours, mm/h) of the day's rain, or None."""
        modes = list(WEATHER)
        rng = random.Random(day.toordinal() * 31 + modes.index(self.mode))
        if rng.random() >= WEATHER[self.mode][1]:
            return None
        hours = rng.uniform(1.5, 5.0)
        return rng.uniform(0, 24 - hours), hours, rng.uniform(1.0, 4.0)

    def rain(self, when):
        """mm/h falling now."""
        event = self.rain_event(when.date())
        hour = when.hour + when.minute / 60
        if event and event[0] <= hour < event[0] + event[1]:
            return event[2]
        return 0.0

    def rain_today(self, when):
        event = self.rain_event(when.date())
        if not event:
            return 0.0
        hour = when.hour + when.minute / 60
        return max(0.0, min(hour - event[0], event[1])) * event[2]

    def temperature(self, when):
        doy = when.timetuple().tm_yday
        hour = when.hour + when.minute / 60
        mean = 10.5 - 13.0 * math.cos(2 * math.pi * (doy - 20) / 365)
        daily = 5.0 * math.sin(2 * math.pi * (hour - 9) / 24)
        days = self._days(when)
        drift = 2.0 * math.sin(2 * math.pi * days / 5.3 + 1.0) + math.sin(2 * math.pi * days / 2.1)
        cooling = -3.0 if self.rain(when) else 0.0
        return mean + daily + drift + cooling + WEATHER[self.mode][0] + self.offset

    def humidity(self, when):
        hour = when.hour + when.minute / 60
        rh = 72 - 22 * math.sin(2 * math.pi * (hour - 9) / 24) + WEATHER[self.mode][2]
        if season(when) == "winter":
            rh += 5
        if self.rain(when):
            rh = max(rh, 93)
        return min(100.0, max(15.0, rh))

    def pressure(self, when):
        return 1013 + 7 * math.sin(2 * math.pi * self._days(when) / 6.7) - (9 if self.rain(when) else 0)

    def light(self, when):
        """Lux on an open bed."""
        doy = when.timetuple().tm_yday
        hour = when.hour + when.minute / 60
        decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + doy) / 365)
        lat, angle = math.radians(LATITUDE), math.radians(15 * (hour - 12.5))
        elevation = math.asin(math.sin(lat) * math.sin(decl)
                              + math.cos(lat) * math.cos(decl) * math.cos(angle))
        if elevation <= 0:
            return 0.0
        clouds = 0.15 if self.rain(when) else (
            0.95 if self.mode in ("drought", "heatwave")
            else 0.75 + 0.15 * math.sin(2 * math.pi * self._days(when) / 3.3))
        return 110000 * math.sin(elevation) ** 1.15 * clouds


class Bed:
    def __init__(self, number, crop, rng):
        self.device = f"caretaker_bed_{number}"
        self.k = CROP_FACTOR.get(crop, 1.0)
        self.shade = rng.uniform(0.85, 1.0)
        self.moisture = rng.uniform(38, 44)
        self.pump_until = 0.0  # time.monotonic() the pump runs until

    def step(self, weather, when, hours, max_sun):
        temp, rh = weather.temperature(when), weather.humidity(when)
        sun = min(1.0, weather.light(when) * self.shade / max_sun)
        et = 0.5 * max(0.0, (temp + 5) / 30) * (0.15 + 0.85 * sun) * (1.5 - rh / 100)
        self.moisture -= self.k * et * hours * PERCENT_PER_MM
        self.moisture += weather.rain(when) * 0.8 * hours * PERCENT_PER_MM
        if self.moisture > FIELD_CAPACITY:
            self.moisture -= (self.moisture - FIELD_CAPACITY) * (1 - math.exp(-hours / 6))
        self.moisture = max(5.0, self.moisture)

    def pump(self, real_dt):
        running = min(real_dt, max(0.0, self.pump_until - time.monotonic()))
        self.moisture = min(60.0, self.moisture + running * PUMP_PERCENT_PER_S)

    def reading(self, weather, when, started, rng):
        lux = weather.light(when) * self.shade
        reading = {
            "device_id": self.device,
            "uptime_ms": int((time.monotonic() - started) * 1000),
            "air_temperature_c": round(weather.temperature(when) + rng.gauss(0, 0.15), 2),
            "air_humidity_percent": round(weather.humidity(when) + rng.gauss(0, 0.5), 2),
            "air_pressure_hpa": round(weather.pressure(when) + rng.gauss(0, 0.1), 2),
            "soil_moisture_pct": round(self.moisture + rng.gauss(0, 0.3), 1),
            "light_lux": round(lux),
            "pump": True,
            "measured_at": when.isoformat(),
        }
        for name, weight in SPECTRUM:
            reading[f"light_{name}"] = min(65535, int(lux * weight * 0.25 * rng.uniform(0.98, 1.02)))
        return reading


def post(url, body):
    request = urllib.request.Request(url, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--backend", default="http://localhost:8000")
    args = parser.parse_args()
    backend = args.backend.rstrip("/")

    rng = random.Random(4791)
    beds = [Bed(i + 1, crop, rng) for i, (*_, crop) in enumerate(world.BEDS)]
    weather = Weather()
    clock = datetime.now().astimezone().replace(microsecond=0)
    controls = {"speed": 60, "weather": "normal", "temp_offset_c": 0.0, "jump_id": 0}
    jumped = None
    started = last = time.monotonic()
    next_post = [started + i * POST_EVERY / len(beds) for i in range(len(beds))]
    next_state = started
    problem = None
    print(f"Simulated Caretakers {', '.join(b.device for b in beds)} -> {backend}")

    while True:
        now = time.monotonic()
        real_dt, last = now - last, now
        hours = real_dt * controls["speed"] / 3600
        steps = max(1, math.ceil(hours / MAX_STEP_H))
        max_sun = 110000 * 0.95
        for _ in range(steps):
            clock += timedelta(hours=hours / steps)
            for bed in beds:
                bed.step(weather, clock, hours / steps, max_sun)
        for bed in beds:
            bed.pump(real_dt)

        try:
            if now >= next_state:
                next_state = now + STATE_EVERY
                controls = post(f"{backend}/api/sim/state", {
                    "sim_time": clock.isoformat(), "season": season(clock),
                    "air_temp_c": round(weather.temperature(clock), 1),
                    "humidity_pct": round(weather.humidity(clock)),
                    "light_lux": round(weather.light(clock)),
                    "raining": weather.rain(clock) > 0,
                    "rain_today_mm": round(weather.rain_today(clock), 1)})
                weather.mode, weather.offset = controls["weather"], controls["temp_offset_c"]
                if jumped is None:
                    jumped = controls["jump_id"]
                elif controls["jump_id"] != jumped and controls.get("jump_to"):
                    jumped = controls["jump_id"]
                    month, day = SEASON_START[controls["jump_to"]]
                    clock = clock.replace(month=month, day=day, hour=8, minute=0, second=0)
                    print(f"Jumped to {controls['jump_to']}: {clock:%Y-%m-%d %H:%M}")
            for i, bed in enumerate(beds):
                if now >= next_post[i]:
                    next_post[i] = now + POST_EVERY
                    saved = post(f"{backend}/api/monitoring/readings",
                                 bed.reading(weather, clock, started, rng))
                    seconds = saved.get("water_seconds", 0)
                    if seconds:
                        bed.pump_until = max(bed.pump_until, now) + seconds
                        print(f"{bed.device}: pump on for {seconds} s at {bed.moisture:.0f}%")
            if problem:
                print("Backend reachable again")
                problem = None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if str(exc) != problem:
                problem = str(exc)
                print(f"Can't reach {backend} ({exc}), retrying")
            time.sleep(2)
        time.sleep(0.05)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
