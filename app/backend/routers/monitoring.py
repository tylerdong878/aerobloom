"""Sensor readings from the Caretaker ESP32 (monitoring/firmware), and pairing devices with a garden."""

from datetime import datetime, time, timedelta
from typing import Literal, cast
from zoneinfo import ZoneInfo

from anyio import from_thread
from fastapi import APIRouter, HTTPException, Response
from psycopg import sql
from pydantic import BaseModel, Field, field_validator

import watering
from auth import CurrentUser
from database import connect, garden_or_404, require_owner
from devices import Caretaker, Device, DeviceKind, IssuedDevice, issue_token
from routers.drone import disconnect

router = APIRouter(prefix="/api", tags=["monitoring"])


class Measurements(BaseModel):
    """One set of measurements, as the ESP32 sends it every few seconds.
    Each field is a column of the readings table, under the same name."""

    uptime_ms: int
    # AS7341 spectral channels, raw counts. Each sensor's values are left out (null) when
    # the Caretaker has no such sensor, or it failed, so the soil and pump keep working.
    light_415nm: int | None = None
    light_445nm: int | None = None
    light_480nm: int | None = None
    light_515nm: int | None = None
    light_555nm: int | None = None
    light_590nm: int | None = None
    light_630nm: int | None = None
    light_680nm: int | None = None
    light_clear: int | None = None
    light_nir: int | None = None
    # BME280
    air_temperature_c: float | None = None
    air_humidity_percent: float | None = None
    air_pressure_hpa: float | None = None
    # From a Caretaker with a soil probe, a calibrated light sensor or a pump
    soil_moisture_pct: float | None = Field(None, ge=0, le=100)
    light_lux: float | None = None
    pump: bool = False
    # The device's own clock, with its UTC offset. Quiet hours and runs a day go by it,
    # so the simulator's fast clock works the same way.
    measured_at: datetime | None = None


class Reading(Measurements):
    device_id: str


class StoredReading(BaseModel):
    id: int
    received_at: datetime
    reading: Reading


class SavedReading(StoredReading):
    """The reply to a reading: run the pump this long now (usually 0)."""

    water_seconds: int = 0


class GardenDevice(Device):
    last_seen_at: datetime | None
    paired: bool  # it has a token that works; False once an owner revokes it
    simulated: bool  # made by seed_sim_garden.py for the simulator


class DevicePairing(BaseModel):
    device_id: str = Field(min_length=1, max_length=64)  # a name of your choosing
    name: str | None = Field(None, max_length=60)
    kind: DeviceKind = "caretaker"


@router.post("/monitoring/readings", status_code=201, response_model=SavedReading)
def save_reading(measurements: Measurements, device: Caretaker):
    """Store one reading for the garden the Caretaker is paired with. The ESP32 calls this,
    with the token from pairing it; see monitoring/firmware/include/secrets.h.

    A soil reading is also each of the device's beds' moisture. With pump: true the reply
    may say to water (watering.py): run the pump for water_seconds, now."""
    reading = Reading(**measurements.model_dump(), device_id=device.id)
    fields = list(Reading.model_fields)
    with connect() as db:
        row = db.execute(
            sql.SQL(
                "INSERT INTO readings ({}, garden_id) VALUES ({}, %s) RETURNING id, ts"
            ).format(
                sql.SQL(", ").join(map(sql.Identifier, fields)),
                sql.SQL(", ").join(sql.Placeholder() * len(fields)),
            ),
            (*reading.model_dump().values(), device.garden_id),
        ).fetchone()
        assert row is not None
        seconds = watering.on_reading(
            db,
            device.id,
            device.garden_id,
            reading.soil_moisture_pct,
            reading.pump,
            reading.measured_at,
        )
    return SavedReading(id=row["id"], received_at=row["ts"], reading=reading, water_seconds=seconds)


@router.get("/gardens/{garden_id}/readings/latest", response_model=StoredReading | None)
def latest_reading(garden_id: int, user: CurrentUser):
    """The garden's most recent reading, or null before its Caretaker has sent any."""
    with connect(user) as db:
        _ = garden_or_404(db, garden_id)
        row = db.execute(
            "SELECT * FROM readings WHERE garden_id = %s ORDER BY ts DESC LIMIT 1",
            (garden_id,),
        ).fetchone()
    if row is None:
        return None
    return StoredReading(
        id=row["id"], received_at=row["ts"], reading=Reading.model_validate(row)
    )


HistoryRange = Literal["1h", "24h", "7d", "30d"]

# How far back each range looks, and how long a stretch one point on its charts averages:
# 60, 288, 168 and 120 points, so a chart never pulls the raw readings, one a second. The hour,
# a minute a point, is for watching a Caretaker's readings come in.
RANGES: dict[HistoryRange, tuple[timedelta, timedelta]] = {
    "1h": (timedelta(hours=1), timedelta(minutes=1)),
    "24h": (timedelta(hours=24), timedelta(minutes=5)),
    "7d": (timedelta(days=7), timedelta(hours=1)),
    "30d": (timedelta(days=30), timedelta(hours=6)),
}
# The AS7341's spectral channels, in the order ReadingBucket.spectrum lists them
SPECTRUM_NM = [415, 445, 480, 515, 555, 590, 630, 680]


class ReadingBucket(BaseModel):
    """The readings from one stretch of time, averaged. The values are null for a stretch
    with no readings; the air values also when the BME280 read none of them properly."""

    ts: datetime  # when the stretch starts
    readings: int
    temperature_c: float | None
    temperature_min_c: float | None
    temperature_max_c: float | None
    humidity_percent: float | None
    humidity_min_percent: float | None
    humidity_max_percent: float | None
    pressure_hpa: float | None
    light_clear: float | None
    light_nir: float | None
    spectrum: list[float] | None  # raw counts per channel, in ReadingHistory.channels_nm order

    @field_validator("*")
    @classmethod
    def _rounded(cls, value: object) -> object:
        # Averages come with 15 digits; two keep the response small and lose nothing visible.
        if isinstance(value, float):
            return round(value, 2)
        if isinstance(value, list):
            return [round(count, 1) for count in cast(list[float], value)]
        return value


class ReadingHistory(BaseModel):
    range: HistoryRange
    bucket_seconds: int
    channels_nm: list[int]
    buckets: list[ReadingBucket]  # oldest first, one per stretch, none skipped


# Averages each stretch, keeping only the air readings the BME280 got right (the same
# bounds as airReadingValid on the dashboard), and lists empty stretches too.
_HISTORY = """
WITH binned AS (
    SELECT date_bin(%(step)s, ts, %(origin)s) AS bin, *,
           air_temperature_c BETWEEN -40 AND 85 AND air_pressure_hpa BETWEEN 300 AND 1100 AS air_ok
    FROM readings
    WHERE garden_id = %(garden)s AND ts >= %(since)s
), stats AS (
    SELECT bin,
           count(*) AS readings,
           avg(air_temperature_c) FILTER (WHERE air_ok) AS temperature_c,
           min(air_temperature_c) FILTER (WHERE air_ok) AS temperature_min_c,
           max(air_temperature_c) FILTER (WHERE air_ok) AS temperature_max_c,
           avg(air_humidity_percent) FILTER (WHERE air_ok) AS humidity_percent,
           min(air_humidity_percent) FILTER (WHERE air_ok) AS humidity_min_percent,
           max(air_humidity_percent) FILTER (WHERE air_ok) AS humidity_max_percent,
           avg(air_pressure_hpa) FILTER (WHERE air_ok) AS pressure_hpa,
           avg(light_clear) AS light_clear,
           avg(light_nir) AS light_nir,
           -- null, not a list of nulls, when no reading in the stretch had the light sensor
           CASE WHEN count(light_415nm) > 0 THEN
               ARRAY[avg(light_415nm), avg(light_445nm), avg(light_480nm), avg(light_515nm),
                     avg(light_555nm), avg(light_590nm), avg(light_630nm), avg(light_680nm)]
           END AS spectrum
    FROM binned
    GROUP BY bin
)
SELECT bins.ts, coalesce(stats.readings, 0) AS readings,
       stats.temperature_c, stats.temperature_min_c, stats.temperature_max_c,
       stats.humidity_percent, stats.humidity_min_percent, stats.humidity_max_percent,
       stats.pressure_hpa, stats.light_clear, stats.light_nir, stats.spectrum
FROM generate_series(date_bin(%(step)s, %(since)s, %(origin)s), now(), %(step)s) AS bins (ts)
LEFT JOIN stats ON stats.bin = bins.ts
ORDER BY bins.ts
"""


@router.get("/gardens/{garden_id}/readings", response_model=ReadingHistory)
def reading_history(garden_id: int, user: CurrentUser, range: HistoryRange = "24h"):
    """The garden's air and light over the range, averaged into evenly spaced stretches
    (a minute for 1h, 5 minutes for 24h, an hour for 7d, 6 hours for 30d) that start on the
    garden's local midnight. Stretches with no readings are still listed, so charts show gaps."""
    span, step = RANGES[range]
    with connect(user) as db:
        garden = garden_or_404(db, garden_id)
        zone = ZoneInfo(garden["timezone"])
        rows = db.execute(
            _HISTORY,
            {
                "garden": garden_id,
                "step": step,
                "since": datetime.now().astimezone() - span,
                # Today's local midnight, so 6-hour stretches start at 0:00, 6:00, 12:00 and
                # 18:00 there. A fixed date like 2000-01-01 would carry January's UTC offset,
                # an hour off all summer. (Stretches before a daylight saving change this
                # month are an hour off; the charts' date labels don't depend on them.)
                "origin": datetime.combine(datetime.now(zone).date(), time(), zone),
            },
        ).fetchall()
    return ReadingHistory(
        range=range,
        bucket_seconds=int(step.total_seconds()),
        channels_nm=SPECTRUM_NM,
        buckets=[ReadingBucket.model_validate(row) for row in rows],
    )


@router.get("/gardens/{garden_id}/devices", response_model=list[GardenDevice])
def list_devices(garden_id: int, user: CurrentUser):
    with connect(user) as db:
        _ = garden_or_404(db, garden_id)
    # As the backend, since members can't see even whether a device has a token
    with connect() as db:
        rows = db.execute(
            """SELECT id, name, kind, last_seen_at, token_hash IS NOT NULL AS paired, simulated
               FROM devices WHERE garden_id = %s ORDER BY id""",
            (garden_id,),
        ).fetchall()
    return [GardenDevice.model_validate(row) for row in rows]


@router.post("/gardens/{garden_id}/devices", response_model=IssuedDevice, status_code=201)
def pair_device(garden_id: int, pairing: DevicePairing, user: CurrentUser):
    """Pair a Caretaker or the drone's ground station with this garden. Owners only.

    The answer holds the device's token, shown only this once. Pairing a device again gives
    it a new token, and the old one stops working, such as after a laptop goes missing.
    """
    with connect(user) as db:
        require_owner(db, garden_id, "pair devices")
    with connect() as db:
        issued = issue_token(db, garden_id, pairing.device_id, pairing.name, pairing.kind)
    if issued is None:
        raise HTTPException(409, f"{pairing.device_id} is paired with another garden.")
    from_thread.run(disconnect, pairing.device_id)  # it was using the old token
    return issued


@router.delete(
    "/gardens/{garden_id}/devices/{device_id}/token",
    status_code=204,
    response_class=Response,
)
def revoke_device(garden_id: int, device_id: str, user: CurrentUser):
    """Stop the device's token working, such as for a lost laptop. Owners only.

    The device stays in the garden with its history and beds; pairing it again gives it a
    new token.
    """
    with connect(user) as db:
        require_owner(db, garden_id, "revoke devices")
    with connect() as db:
        revoked = db.execute(
            "UPDATE devices SET token_hash = NULL WHERE id = %s AND garden_id = %s RETURNING id",
            (device_id, garden_id),
        ).fetchone()
    if revoked is None:
        raise HTTPException(404, f"Device {device_id} not found")
    from_thread.run(disconnect, device_id)
    return Response(status_code=204)
