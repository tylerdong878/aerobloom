"""Pumps: when to water a bed, and telling its Caretaker to.

A Caretaker with a pump says so in its readings (pump: true), and runs its pump for the
water_seconds in the reply to a reading. A bed is watered by the Caretaker in its
device_id. Watering is asked for by hand (POST /api/water), or by the garden's schedule
for beds with auto_water on: smart mode once the soil is below the bed's threshold, fixed
mode at the set time on the set days. Both keep to quiet hours and max runs a day, each
while it's on, by the Caretaker's own clock (measured_at) when it sends one.

Each watering is a device_commands row, so nothing is lost if the backend restarts:
pending until the next reply carries it (sent), and done once the pump has had time to
finish, when the next soil reading becomes the run's moisture_after.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from database import Db
from routers.activity import record_event
from routers.schedule import ScheduleSettings, load_settings

Trigger = Literal["manual", "sensor", "schedule"]

# A pump Caretaker that reported this recently can water
PUMP_ONLINE = timedelta(seconds=30)
# After a run, wait this long before the schedule waters the same bed again, so the soil
# has time to show it
COOLDOWN = timedelta(seconds=60)
# A command the Caretaker didn't pick up in this long is given up on
PICKUP_WITHIN = timedelta(minutes=10)
LITERS_PER_SECOND = 0.03  # peristaltic pump
# A dry bed alerts once, and again only after it has been this far above its threshold
DRY_HYSTERESIS = 5

_WHY: dict[Trigger, str] = {"manual": "by hand", "sensor": "soil dry", "schedule": "scheduled"}


def pump_ready(pump_seen_at: datetime | None) -> bool:
    return pump_seen_at is not None and datetime.now(UTC) - pump_seen_at < PUMP_ONLINE


def request(
    db: Db,
    bed: DictRow,
    seconds: int,
    trigger: Trigger,
    moisture: float | None,
    local_day: date,
    requested_by: UUID | None = None,
) -> DictRow:
    """Queue a run for the Caretaker's next reply and record it. bed needs id, garden_id and
    device_id. db runs as the backend. Returns the watering_runs row."""
    command = db.execute(
        """INSERT INTO device_commands (device_id, garden_id, type, payload, requested_by)
           VALUES (%s, %s, 'water', %s, %s) RETURNING id""",
        (bed["device_id"], bed["garden_id"], Jsonb({"bed_id": bed["id"], "seconds": seconds}), requested_by),
    ).fetchone()
    assert command is not None
    run = db.execute(
        """INSERT INTO watering_runs (garden_id, bed_id, trigger, requested_by, command_id,
                                      seconds, liters, moisture_before, local_day)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING *""",
        (
            bed["garden_id"],
            bed["id"],
            trigger,
            requested_by,
            command["id"],
            seconds,
            round(seconds * LITERS_PER_SECOND, 2),
            moisture,
            local_day,
        ),
    ).fetchone()
    assert run is not None
    soil = f"Soil {moisture:.0f}%" if moisture is not None else "Watering"
    record_event(db, bed["garden_id"], "water", f"Watered {seconds} s ({_WHY[trigger]})", soil, bed["id"])
    return run


def on_reading(
    db: Db,
    device_id: str,
    garden_id: int,
    moisture: float | None,
    pump: bool,
    measured_at: datetime | None,
) -> int:
    """Called for every reading, in its transaction (as the backend); returns the seconds
    to water for, for the reply."""
    now = datetime.now(UTC)
    if pump:
        _ = db.execute("UPDATE devices SET pump_seen_at = %s WHERE id = %s", (now, device_id))
    local = measured_at or now.astimezone(_zone(db, garden_id))
    beds = db.execute(
        "SELECT * FROM beds WHERE device_id = %s AND garden_id = %s ORDER BY id",
        (device_id, garden_id),
    ).fetchall()

    # Runs whose pump has had time to finish are done; this reading shows what they did
    finished = db.execute(
        """UPDATE device_commands SET status = 'done', acked_at = %(now)s
           WHERE device_id = %(device)s AND status = 'sent'
             AND sent_at + make_interval(secs => (payload->>'seconds')::int) <= %(now)s
           RETURNING id""",
        {"now": now, "device": device_id},
    ).fetchall()
    if finished and moisture is not None:
        _ = db.execute(
            "UPDATE watering_runs SET moisture_after = %s WHERE command_id = ANY(%s)",
            (moisture, [row["id"] for row in finished]),
        )

    if moisture is not None:
        settings = load_settings(db, garden_id)
        queued = _has_pending(db, device_id)
        for bed in beds:
            _ = db.execute(
                "INSERT INTO soil_readings (device_id, garden_id, bed_id, ts, moisture_pct) VALUES (%s, %s, %s, %s, %s)",
                (device_id, garden_id, bed["id"], now, moisture),
            )
            _check_dry(db, bed, moisture, now)
            # One run at a time per Caretaker; another bed's turn comes with a later reading
            if pump and bed["auto_water"] and not queued:
                trigger = _due(db, settings, bed, moisture, local, now)
                if trigger:
                    _ = request(db, bed, bed["water_seconds"], trigger, moisture, local.date())
                    queued = True

    return _deliver(db, device_id, now)


def _deliver(db: Db, device_id: str, now: datetime) -> int:
    """Hands the device its pending commands; returns their seconds of watering."""
    stale = db.execute(
        """UPDATE device_commands SET status = 'failed', acked_at = %s
           WHERE device_id = %s AND status = 'pending' AND created_at < %s
           RETURNING id, garden_id, payload""",
        (now, device_id, now - PICKUP_WITHIN),
    ).fetchall()
    for command in stale:
        # It never ran, so it isn't a watering
        _ = db.execute("DELETE FROM watering_runs WHERE command_id = %s", (command["id"],))
        record_event(
            db,
            command["garden_id"],
            "alert",
            "Watering didn't start",
            "The Caretaker stopped reporting",
            command["payload"].get("bed_id"),
        )
    sent = db.execute(
        """UPDATE device_commands SET status = 'sent', sent_at = %s
           WHERE device_id = %s AND status = 'pending' RETURNING payload""",
        (now, device_id),
    ).fetchall()
    return sum(int(command["payload"].get("seconds", 0)) for command in sent)


def _has_pending(db: Db, device_id: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM device_commands WHERE device_id = %s AND status = 'pending' LIMIT 1",
        (device_id,),
    ).fetchone()
    return row is not None


def _check_dry(db: Db, bed: DictRow, moisture: float, now: datetime):
    threshold: int = bed["threshold_pct"]
    if moisture < threshold and bed["dry_since"] is None:
        _ = db.execute("UPDATE beds SET dry_since = %s WHERE id = %s", (now, bed["id"]))
        record_event(
            db, bed["garden_id"], "alert", f"Soil dry: {moisture:.0f}%", f"Below {threshold}%", bed["id"]
        )
    elif moisture >= threshold + DRY_HYSTERESIS and bed["dry_since"] is not None:
        _ = db.execute("UPDATE beds SET dry_since = NULL WHERE id = %s", (bed["id"],))


def _due(
    db: Db,
    settings: ScheduleSettings,
    bed: DictRow,
    moisture: float,
    local: datetime,
    now: datetime,
) -> Trigger | None:
    """The schedule's reason to water this bed now, or None."""
    last = db.execute(
        "SELECT max(ts) AS ts FROM watering_runs WHERE bed_id = %s", (bed["id"],)
    ).fetchone()
    if last is not None and last["ts"] is not None and now - last["ts"] < COOLDOWN:
        return None
    rules = settings.rules
    if rules.quiet_hours_on and _within(local.time(), _hhmm(rules.quiet_start), _hhmm(rules.quiet_end)):
        return None
    day = local.date()
    runs = db.execute(
        "SELECT trigger FROM watering_runs WHERE bed_id = %s AND local_day = %s AND trigger <> 'manual'",
        (bed["id"], day),
    ).fetchall()
    if rules.max_runs_on and len(runs) >= rules.max_runs_per_day:
        return None
    if settings.mode == "smart":
        return "sensor" if moisture < bed["threshold_pct"] else None
    fixed = settings.fixed
    if (
        _js_weekday(day) in fixed.days
        and local.time() >= _hhmm(fixed.time)
        and not any(run["trigger"] == "schedule" for run in runs)
    ):
        return "schedule"
    return None


def garden_today(db: Db, garden_id: int) -> date:
    return datetime.now(_zone(db, garden_id)).date()


def _zone(db: Db, garden_id: int) -> ZoneInfo:
    row = db.execute("SELECT timezone FROM gardens WHERE id = %s", (garden_id,)).fetchone()
    return ZoneInfo(row["timezone"] if row else "UTC")


def _hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def _within(t: time, start: time, end: time) -> bool:
    """Whether t is in [start, end), which may wrap past midnight."""
    return start <= t < end if start <= end else t >= start or t < end


def _js_weekday(day: date) -> int:
    return (day.weekday() + 1) % 7
