"""The simulated garden: its clock, weather, snow and wet ground, and a Caretaker per sim
bed (soil and pumps), posted to the dashboard backend exactly like the real ESP32s
(monitoring/firmware), so the watering loop runs with no hardware.

The sim owns its controls: time speed, weather, a temperature offset and jumps to a
season or ahead in time. With ROS, aerobloom_sim's `garden` node runs this and takes them
from the sim window's keys or `ros2 param set /garden ...`, and publishes the garden for
the renderers. On its own, the controls are flags:

    python3 -m sim.caretaker                                 # from sim/src
    python3 -m sim.caretaker --weather rainy --season winter --speed 1440
    python3 -m sim.caretaker --backend http://192.168.1.20:8000

One Caretaker per sim bed, device caretaker_bed_<n>, each signing in with its device token
from sim/garden.json (made by app/backend/seed_sim_garden.py, which also makes the beds),
and sending the real one's BME280 and AS7341 readings plus a soil
probe, light in lux and `pump: true`; a reply with water_seconds runs its pump. That is
all the dashboard gets: like the real garden, it only knows what the sensors read. The
weather, season and time live here. The weather follows a Boston-like
year; soil dries with heat, sun and dry air, and gets wet with rain, melting snow and
watering. Standard library only.
"""

import argparse
import json
import math
import random
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# Written by app/backend/seed_sim_garden.py: each Caretaker's token, and the beds' ids
GARDEN_FILE = Path(__file__).resolve().parents[2] / "garden.json"
from datetime import datetime, timedelta

from . import world
from .seasons import SEASON_START, season, sun_position

POST_EVERY = 2.0  # real seconds between one Caretaker's readings
SHOW_EVERY = 0.2  # real seconds between updates for the renderers
MAX_STEP_H = 0.25  # soil is integrated in steps no longer than this, simulated hours
MAX_SPEED = 8760  # simulated seconds per real second: a year an hour
CROP_FACTOR = {"tomato": 1.15, "lettuce": 0.9, "flower": 0.8, "basil": 1.0}
WEATHER = {  # temperature shift, chance of a rainy day, humidity shift
    "normal": (0.0, 0.3, 0.0),
    "rainy": (-2.0, 0.75, 8.0),
    "drought": (3.0, 0.0, -20.0),
    "heatwave": (9.0, 0.05, -15.0),
}
DRIZZLE = 0.4  # mm/h between the showers of rainy weather
SNOW_BELOW_C = 0.5  # precipitation falls as snow at or below this
SNOW_CM_PER_MM = 1.0  # fresh snow is about ten times its water
SNOW_ON_JUMP_CM = 8.0  # jumping to winter starts with a typical cover
PERCENT_PER_MM = 0.7  # soil moisture per mm of water in a ~30 cm raised bed
FIELD_CAPACITY = 45.0  # wetter than this drains away within hours
PUMP_PERCENT_PER_S = 0.6  # a 40 s run adds about 24 %
# AS7341 channel response to daylight, raw counts per lux at the firmware's gain
SPECTRUM = [("415nm", 0.35), ("445nm", 0.55), ("480nm", 0.7), ("515nm", 0.8), ("555nm", 0.85),
            ("590nm", 0.8), ("630nm", 0.75), ("680nm", 0.6), ("clear", 1.0), ("nir", 0.5)]
MAX_LUX = 110000 * 0.95


class Weather:
    def __init__(self):
        self.mode, self.offset = "normal", 0.0

    def _days(self, when):
        return when.toordinal() + (when.hour + when.minute / 60) / 24

    def rain_event(self, day):
        """(start hour, hours, mm/h) of the day's shower, or None."""
        modes = list(WEATHER)
        rng = random.Random(day.toordinal() * 31 + modes.index(self.mode))
        if rng.random() >= WEATHER[self.mode][1]:
            return None
        hours = rng.uniform(1.5, 5.0)
        return rng.uniform(0, 24 - hours), hours, rng.uniform(1.0, 4.0)

    def rain(self, when):
        """mm/h of rain or snow (as water) falling now."""
        event = self.rain_event(when.date())
        hour = when.hour + when.minute / 60
        if event and event[0] <= hour < event[0] + event[1]:
            return event[2]
        return DRIZZLE if self.mode == "rainy" else 0.0

    def rain_today(self, when):
        event = self.rain_event(when.date())
        hour = when.hour + when.minute / 60
        shower = max(0.0, min(hour - event[0], event[1])) if event else 0.0
        drizzle = DRIZZLE * (hour - shower) if self.mode == "rainy" else 0.0
        return shower * event[2] + drizzle if event else drizzle

    def temperature(self, when):
        doy = when.timetuple().tm_yday
        hour = when.hour + when.minute / 60
        mean = 10.5 - 13.0 * math.cos(2 * math.pi * (doy - 20) / 365)
        daily = 5.0 * math.sin(2 * math.pi * (hour - 9) / 24)
        days = self._days(when)
        drift = 2.0 * math.sin(2 * math.pi * days / 5.3 + 1.0) + math.sin(2 * math.pi * days / 2.1)
        cooling = -3.0 if self.rain(when) > DRIZZLE else 0.0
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

    def clearness(self, when):
        """Share of the sunlight the clouds let through."""
        if self.rain(when):
            return 0.15
        if self.mode in ("drought", "heatwave"):
            return 0.95
        return 0.75 + 0.15 * math.sin(2 * math.pi * self._days(when) / 3.3)

    def light(self, when):
        """Lux on an open bed."""
        elevation = math.radians(sun_position(when)[0])
        if elevation <= 0:
            return 0.0
        return 110000 * math.sin(elevation) ** 1.15 * self.clearness(when)


class Bed:
    def __init__(self, number, crop, rng):
        self.device = f"caretaker_bed_{number}"
        self.k = CROP_FACTOR.get(crop, 1.0)
        self.shade = rng.uniform(0.85, 1.0)
        self.moisture = rng.uniform(38, 44)
        self.pump_until = 0.0  # time.monotonic() the pump runs until

    def step(self, temp, rh, lux, water_mm_h, hours):
        sun = min(1.0, lux * self.shade / MAX_LUX)
        et = 0.5 * max(0.0, (temp + 5) / 30) * (0.15 + 0.85 * sun) * (1.5 - rh / 100)
        self.moisture -= self.k * et * hours * PERCENT_PER_MM
        self.moisture += water_mm_h * 0.8 * hours * PERCENT_PER_MM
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


class Garden:
    """The garden's clock, weather, beds, snow cover and wet ground. Thread-safe: the
    controls can change while another thread runs it."""

    def __init__(self, speed=60, weather="normal", temp_offset_c=0.0, start=None):
        self.lock = threading.Lock()
        self.rng = random.Random(4791)
        self.beds = [Bed(i + 1, crop, self.rng) for i, (*_, crop) in enumerate(world.BEDS)]
        self.weather = Weather()
        self.clock = start or datetime.now().astimezone().replace(microsecond=0)
        self.snow_cm = 0.0
        self.wetness = 0.0  # 0 dry .. 1 soaked: darkens the ground, puddles on the paths
        self.speed = 0
        self.set(speed=speed, weather=weather, temp_offset_c=temp_offset_c)

    def set(self, speed=None, weather=None, temp_offset_c=None):
        """Change the controls. Raises ValueError for one out of range."""
        if speed is not None and not 0 <= speed <= MAX_SPEED:
            raise ValueError(f"speed must be 0..{MAX_SPEED} simulated s per real s")
        if weather is not None and weather not in WEATHER:
            raise ValueError(f"weather must be one of {', '.join(WEATHER)}")
        if temp_offset_c is not None and not -15 <= temp_offset_c <= 15:
            raise ValueError("temp_offset_c must be -15..15")
        with self.lock:
            if speed is not None:
                self.speed = int(speed)
            if weather is not None:
                self.weather.mode = weather
            if temp_offset_c is not None:
                self.weather.offset = float(temp_offset_c)

    def jump(self, to):
        """To a season's mid month at 8:00 ("winter"), or ahead in time ("+3h"). Returns
        the new clock; raises ValueError for anything else."""
        with self.lock:
            if to in SEASON_START:
                month, day = SEASON_START[to]
                self.clock = self.clock.replace(month=month, day=day, hour=8, minute=0, second=0)
                self.snow_cm = SNOW_ON_JUMP_CM if to == "winter" else 0.0
                self.wetness = 0.0
            elif to.startswith("+") and to.endswith("h"):
                try:
                    hours = float(to[1:-1])
                except ValueError:
                    hours = -1.0
                if not 0 < hours <= 24 * 30:
                    raise ValueError("jump ahead by +<hours>h, up to 30 days")
                self._advance(hours)
            else:
                raise ValueError(f"jump to {', '.join(SEASON_START)} or +<hours>h, not {to!r}")
            return self.clock

    def advance(self, real_dt):
        with self.lock:
            self._advance(real_dt * self.speed / 3600)
            for bed in self.beds:
                bed.pump(real_dt)

    def _advance(self, hours):
        steps = max(1, math.ceil(hours / MAX_STEP_H))
        for _ in range(steps):
            self.clock += timedelta(hours=hours / steps)
            self._step(hours / steps)

    def _step(self, hours):
        w, when = self.weather, self.clock
        temp, rh, lux, falling = w.temperature(when), w.humidity(when), w.light(when), w.rain(when)
        sun = min(1.0, lux / MAX_LUX)
        water = 0.0
        if falling and temp <= SNOW_BELOW_C:
            self.snow_cm += falling * hours * SNOW_CM_PER_MM
        else:
            water += falling
            self.wetness = min(1.0, self.wetness + falling * hours * 0.5)
        if self.snow_cm:
            # Warm air, sun and rain melt it; the melt soaks in like rain
            melt = hours * (0.25 * max(0.0, temp) + 0.8 * sun * (temp > -2) + 0.3 * (water > 0))
            melt = min(self.snow_cm, melt)
            self.snow_cm -= melt
            water += melt / SNOW_CM_PER_MM / hours if hours else 0.0
            self.wetness = min(1.0, self.wetness + melt * 0.08)
        elif not falling:
            self.wetness = max(0.0, self.wetness - hours * (0.03 + 0.012 * max(0.0, temp) + 0.25 * sun))
        for bed in self.beds:
            bed.step(temp, rh, lux, water, hours)

    def state(self):
        """What the sim window shows and the renderers draw."""
        with self.lock:
            w, when = self.weather, self.clock
            temp, falling = w.temperature(when), w.rain(when)
            snowing = bool(falling) and temp <= SNOW_BELOW_C
            elevation, azimuth = sun_position(when)
            return {
                "sim_time": when.isoformat(), "season": season(when),
                "air_temp_c": round(temp, 1), "humidity_pct": round(w.humidity(when)),
                "light_lux": round(w.light(when)),
                "raining": bool(falling) and not snowing, "snowing": snowing,
                "rain_today_mm": round(w.rain_today(when), 1),
                "precipitation_mm_h": round(falling, 2),
                "snow_cm": round(self.snow_cm, 1), "wetness": round(self.wetness, 2),
                "cloud_cover": round(min(1.0, max(0.0, (0.95 - w.clearness(when)) / 0.8)), 2),
                "sun_elevation_deg": round(elevation, 2), "sun_azimuth_deg": round(azimuth, 2),
                "bed_moisture_pct": [round(b.moisture, 1) for b in self.beds],
                "speed": self.speed, "weather": w.mode, "temp_offset_c": w.offset,
            }

    def readings(self, started):
        """(bed, reading) for every Caretaker, now."""
        with self.lock:
            return [(bed, bed.reading(self.weather, self.clock, started, self.rng)) for bed in self.beds]


def tokens():
    """Each Caretaker's device token, by its device name, or {} before the garden is seeded."""
    try:
        return json.loads(GARDEN_FILE.read_text()).get("caretakers", {})
    except (OSError, ValueError):
        return {}


def post(url, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(request, timeout=5) as response:
        data = response.read()
    return json.loads(data) if data else None


def run(garden, backend, stop=None, show=None, log=print):
    """Run the garden until `stop` (a threading.Event) is set: advance it, post the
    Caretakers' readings to the backend, and pass its state to `show`."""
    stop = stop or threading.Event()
    backend = backend.rstrip("/")
    started = last = time.monotonic()
    count = len(garden.beds)
    next_post = [started + i * POST_EVERY / count for i in range(count)]
    next_show = started
    problem = None
    log(f"Simulated Caretakers {', '.join(b.device for b in garden.beds)} -> {backend}")
    signed = tokens()
    if not signed:
        log(f"No device tokens in {GARDEN_FILE}, so the backend will refuse the readings. "
            "Make them with `uv run seed_sim_garden.py <your email>` in app/backend.")

    while not stop.is_set():
        now = time.monotonic()
        garden.advance(now - last)
        last = now
        if show and now >= next_show:
            next_show = now + SHOW_EVERY
            show(garden.state())
        try:
            due = [i for i in range(count) if now >= next_post[i]]
            if due:
                readings = garden.readings(started)
                for i in due:
                    next_post[i] = now + POST_EVERY
                    bed, reading = readings[i]
                    seconds = (post(f"{backend}/api/monitoring/readings", reading,
                                    signed.get(bed.device)) or {}).get("water_seconds", 0)
                    if seconds:
                        bed.pump_until = max(bed.pump_until, now) + seconds
                        log(f"{bed.device}: pump on for {seconds} s at {bed.moisture:.0f}%")
            if problem:
                log("Backend reachable again")
                problem = None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if str(exc) != problem:
                problem = str(exc)
                log(f"Can't reach {backend} ({exc}), retrying")
            stop.wait(2)
        stop.wait(0.05)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--backend", default="http://localhost:8000")
    parser.add_argument("--speed", type=int, default=60, help="simulated s per real s; 0 pauses")
    parser.add_argument("--weather", choices=list(WEATHER), default="normal")
    parser.add_argument("--temp-offset", type=float, default=0.0, help="°C added to the air")
    parser.add_argument("--season", choices=list(SEASON_START), help="start in this season")
    args = parser.parse_args()
    garden = Garden(args.speed, args.weather, args.temp_offset)
    if args.season:
        garden.jump(args.season)
    run(garden, args.backend)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
