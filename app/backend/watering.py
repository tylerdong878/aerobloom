"""Pumps: when to water a bed, and telling its Caretaker to.

A Caretaker with a pump says so in its readings (pump: true) and runs the pump for the
water_seconds in the reply to a reading. A bed is watered by the Caretaker whose device_id
is its sensor_id. Watering is asked for by hand (POST /api/water), or by the schedule for
beds with auto_water: smart mode once the soil is below the bed's threshold, fixed mode
at the set time on the set days. Both keep to quiet hours and max runs a day, by the
Caretaker's own clock (measured_at) when it sends one.
"""

import sqlite3
from datetime import UTC, date, datetime, time, timedelta

from routers.activity import record_event
from routers.schedule import ScheduleSettings, load_settings

# A pump Caretaker that reported this recently can water
PUMP_ONLINE = timedelta(seconds=30)
# After a run, wait this long before the schedule waters the same bed again, so the soil
# has time to show it
COOLDOWN = timedelta(seconds=60)
LITERS_PER_SECOND = 0.03  # peristaltic pump
# A dry bed alerts once, and again only after it has been this far above its threshold
DRY_HYSTERESIS = 5

_pending: dict[str, int] = {}  # device_id -> seconds for its next reply
_runs_queued: dict[str, list[int]] = {}  # device_id -> runs not yet sent to it
# device_id -> runs sent, waiting for a moisture_after, and when its pump will be done
_runs_running: dict[str, tuple[list[int], datetime]] = {}
_pump_seen: dict[str, datetime] = {}  # device_id -> its last reading with a pump
_last_run: dict[int, datetime] = {}  # bed id -> when it was last watered
_dry: set[int] = set()  # beds alerted as dry


def pump_ready(sensor_id: str | None) -> bool:
    seen = _pump_seen.get(sensor_id or "")
    return seen is not None and datetime.now(UTC) - seen < PUMP_ONLINE


def request(
    db: sqlite3.Connection,
    bed_id: int,
    sensor_id: str,
    seconds: int,
    trigger: str,
    moisture: float | None,
    local: datetime | None = None,
) -> int:
    """Queue a run for the Caretaker's next reply and record it; returns the run id."""
    now = datetime.now(UTC)
    local = local or now.astimezone()
    cursor = db.execute(
        """INSERT INTO watering_runs (bed_id, ts, trigger, seconds, liters, moisture_before, local_day)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            bed_id,
            now.isoformat(),
            trigger,
            seconds,
            round(seconds * LITERS_PER_SECOND, 2),
            moisture,
            local.date().isoformat(),
        ),
    )
    assert cursor.lastrowid is not None
    _pending[sensor_id] = _pending.get(sensor_id, 0) + seconds
    _runs_queued.setdefault(sensor_id, []).append(cursor.lastrowid)
    _last_run[bed_id] = now
    why = {"manual": "by hand", "sensor": "soil dry", "schedule": "scheduled"}[trigger]
    soil = f"Soil {moisture:.0f}%" if moisture is not None else "Watering"
    record_event(db, "water", f"Watered {seconds} s ({why})", soil, bed_id)
    return cursor.lastrowid


def on_reading(
    db: sqlite3.Connection,
    device_id: str,
    moisture: float | None,
    pump: bool,
    measured_at: datetime | None,
) -> int:
    """Called for every reading; returns the seconds to water for, for the reply."""
    now = datetime.now(UTC)
    if pump:
        _pump_seen[device_id] = now
    local = measured_at or now.astimezone()
    beds = db.execute("SELECT * FROM beds WHERE sensor_id = ?", (device_id,)).fetchall()
    if moisture is not None:
        # The first reading after the pump has finished shows what a run did
        running = _runs_running.get(device_id)
        if running and now >= running[1]:
            del _runs_running[device_id]
            for run_id in running[0]:
                _ = db.execute(
                    "UPDATE watering_runs SET moisture_after = ? WHERE id = ?",
                    (moisture, run_id),
                )
        settings = load_settings()
        for bed in beds:
            _check_dry(db, bed, moisture)
            if pump and bed["auto_water"] and device_id not in _pending:
                trigger = _due(db, settings, bed, moisture, local, now)
                if trigger:
                    _ = request(
                        db,
                        bed["id"],
                        device_id,
                        bed["water_seconds"],
                        trigger,
                        moisture,
                        local,
                    )
    seconds = _pending.pop(device_id, 0)
    if seconds:
        runs = _runs_queued.pop(device_id, [])
        _runs_running[device_id] = (runs, now + timedelta(seconds=seconds))
    return seconds


def _check_dry(db: sqlite3.Connection, bed: sqlite3.Row, moisture: float):
    threshold: int = bed["threshold_pct"]
    if moisture < threshold and bed["id"] not in _dry:
        _dry.add(bed["id"])
        record_event(
            db, "alert", f"Soil dry: {moisture:.0f}%", f"Below {threshold}%", bed["id"]
        )
    elif moisture >= threshold + DRY_HYSTERESIS:
        _dry.discard(bed["id"])


def _due(
    db: sqlite3.Connection,
    settings: ScheduleSettings,
    bed: sqlite3.Row,
    moisture: float,
    local: datetime,
    now: datetime,
) -> str | None:
    """The schedule's reason to water this bed now, or None."""
    last = _last_run.get(bed["id"])
    if last is not None and now - last < COOLDOWN:
        return None
    rules = settings.rules
    if _within(local.time(), _hhmm(rules.quiet_start), _hhmm(rules.quiet_end)):
        return None
    day = local.date()
    runs = db.execute(
        "SELECT trigger FROM watering_runs WHERE bed_id = ? AND local_day = ? AND trigger != 'manual'",
        (bed["id"], day.isoformat()),
    ).fetchall()
    if len(runs) >= rules.max_runs_per_day:
        return None
    if settings.mode == "smart":
        return "sensor" if moisture < bed["threshold_pct"] else None
    fixed = settings.fixed
    if (
        _js_weekday(day) in fixed.days
        and local.time() >= _hhmm(fixed.time)
        and not any(r["trigger"] == "schedule" for r in runs)
    ):
        return "schedule"
    return None


def _hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def _within(t: time, start: time, end: time) -> bool:
    """Whether t is in [start, end), which may wrap past midnight."""
    return start <= t < end if start <= end else t >= start or t < end


def _js_weekday(day: date) -> int:
    return (day.weekday() + 1) % 7
