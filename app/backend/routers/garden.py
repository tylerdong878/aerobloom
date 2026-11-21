"""Beds and everything recorded about them: sensor history, inspections and watering."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

import watering
from database import connect, media_dir
from routers.schedule import load_settings, next_flight

router = APIRouter(prefix="/api", tags=["garden"])

GRID_COLUMNS = 3
# Air readings older than this aren't shown as "now".
FRESH_FOR = timedelta(hours=1)


class BedFields(BaseModel):
    crop: str = Field(min_length=1, max_length=40)
    planted_on: date | None = None
    plant_count: int = Field(1, ge=1, le=99)
    threshold_pct: int = Field(30, ge=5, le=80)
    water_seconds: int = Field(40, ge=5, le=120)
    auto_water: bool = False
    # The drone waypoint saved next to this bed, e.g. "bed_1"
    waypoint: str | None = Field(None, max_length=40)
    # The device_id of the Caretaker that measures and waters it
    sensor_id: str | None = Field(None, max_length=40)


class BedUpdate(BaseModel):
    crop: str | None = Field(None, min_length=1, max_length=40)
    planted_on: date | None = None
    plant_count: int | None = Field(None, ge=1, le=99)
    threshold_pct: int | None = Field(None, ge=5, le=80)
    water_seconds: int | None = Field(None, ge=5, le=120)
    auto_water: bool | None = None
    waypoint: str | None = Field(None, max_length=40)
    sensor_id: str | None = Field(None, max_length=40)


class Bed(BedFields):
    id: int
    row: int
    col: int
    x_m: float | None
    y_m: float | None


class BedSnapshot(Bed):
    """A bed with its latest readings, as the dashboard shows it."""

    moisture_pct: float | None
    light_lux: float | None
    temp_c: float | None
    humidity_pct: float | None
    inspected_at: datetime | None
    photo_url: str | None  # the latest inspection photo, for the map tile
    pump_ready: bool  # its Caretaker has a pump and is reporting


class BedReading(BaseModel):
    ts: datetime
    moisture_pct: float | None
    light_lux: float | None
    temp_c: float | None
    humidity_pct: float | None


class WateringRun(BaseModel):
    id: int
    bed_id: int
    ts: datetime
    trigger: Literal["schedule", "drone", "manual", "sensor"]
    seconds: int
    liters: float
    moisture_before: float | None
    moisture_after: float | None


class WaterRequest(BaseModel):
    bed_id: int
    seconds: int = Field(ge=5, le=120)


class NextFlight(BaseModel):
    at: datetime
    scope: Literal["all", "flagged"]


class GardenSummary(BaseModel):
    water_today_l: float
    waterings_today: int
    last_inspection_at: datetime | None
    next_flight: NextFlight | None


def _bed(row: sqlite3.Row) -> Bed:
    return Bed.model_validate({**dict(row), "auto_water": bool(row["auto_water"])})


def bed_or_404(db: sqlite3.Connection, bed_id: int) -> Bed:
    row = db.execute("SELECT * FROM beds WHERE id = ?", (bed_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Bed {bed_id} not found")
    return _bed(row)


def _latest(db: sqlite3.Connection, device_id: str | None) -> sqlite3.Row | None:
    """The newest recent reading from the bed's Caretaker, or from any for a bed without
    one (air is much the same across a garden)."""
    row = db.execute(
        f"""SELECT received_at,
                  json_extract(reading, '$.air_temperature_c') AS temp_c,
                  json_extract(reading, '$.air_humidity_percent') AS humidity_pct,
                  json_extract(reading, '$.soil_moisture_pct') AS moisture_pct,
                  json_extract(reading, '$.light_lux') AS light_lux
           FROM readings {"WHERE device_id = ?" if device_id else ""}
           ORDER BY id DESC LIMIT 1""",
        (device_id,) if device_id else (),
    ).fetchone()
    if (
        row is None
        or datetime.now(UTC) - datetime.fromisoformat(row["received_at"]) > FRESH_FOR
    ):
        return None
    return row


def _snapshot(db: sqlite3.Connection, bed: Bed) -> BedSnapshot:
    reading = _latest(db, bed.sensor_id)
    latest = db.execute(
        "SELECT ts FROM inspections WHERE bed_id = ? ORDER BY ts DESC LIMIT 1",
        (bed.id,),
    ).fetchone()
    photo = db.execute(
        "SELECT id FROM inspections WHERE bed_id = ? AND image_path IS NOT NULL ORDER BY ts DESC LIMIT 1",
        (bed.id,),
    ).fetchone()
    return BedSnapshot(
        **bed.model_dump(),
        moisture_pct=reading["moisture_pct"] if reading and bed.sensor_id else None,
        light_lux=reading["light_lux"] if reading else None,
        temp_c=reading["temp_c"] if reading else None,
        humidity_pct=reading["humidity_pct"] if reading else None,
        inspected_at=datetime.fromisoformat(latest["ts"]) if latest else None,
        photo_url=f"/api/inspections/{photo['id']}/image" if photo else None,
        pump_ready=watering.pump_ready(bed.sensor_id),
    )


@router.get("/beds", response_model=list[BedSnapshot])
def list_beds():
    with connect() as db:
        beds = [
            _bed(row) for row in db.execute("SELECT * FROM beds ORDER BY row, col, id")
        ]
        return [_snapshot(db, bed) for bed in beds]


@router.post("/beds", status_code=201, response_model=BedSnapshot)
def create_bed(fields: BedFields):
    """Add a bed in the first free spot of the garden map."""
    with connect() as db:
        taken = {(r["row"], r["col"]) for r in db.execute("SELECT row, col FROM beds")}
        slot = next(
            i for i in range(len(taken) + 1) if divmod(i, GRID_COLUMNS) not in taken
        )
        row, col = divmod(slot, GRID_COLUMNS)
        cursor = db.execute(
            """INSERT INTO beds (crop, planted_on, plant_count, threshold_pct, water_seconds, auto_water, waypoint, sensor_id, row, col)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fields.crop.strip(),
                fields.planted_on.isoformat() if fields.planted_on else None,
                fields.plant_count,
                fields.threshold_pct,
                fields.water_seconds,
                int(fields.auto_water),
                fields.waypoint or None,
                fields.sensor_id or None,
                row,
                col,
            ),
        )
        assert cursor.lastrowid is not None
        return _snapshot(db, bed_or_404(db, cursor.lastrowid))


@router.get("/beds/{bed_id}", response_model=BedSnapshot)
def get_bed(bed_id: int):
    with connect() as db:
        return _snapshot(db, bed_or_404(db, bed_id))


@router.patch("/beds/{bed_id}", response_model=BedSnapshot)
def update_bed(bed_id: int, update: BedUpdate):
    changes = update.model_dump(exclude_unset=True)
    with connect() as db:
        _ = bed_or_404(db, bed_id)
        if changes:
            if changes.get("crop"):
                changes["crop"] = changes["crop"].strip()
            if changes.get("planted_on"):
                changes["planted_on"] = changes["planted_on"].isoformat()
            if "auto_water" in changes:
                changes["auto_water"] = int(bool(changes["auto_water"]))
            for optional in ("waypoint", "sensor_id"):
                if optional in changes:
                    changes[optional] = changes[optional] or None
            columns = ", ".join(f"{name} = ?" for name in changes)
            _ = db.execute(
                f"UPDATE beds SET {columns} WHERE id = ?", (*changes.values(), bed_id)
            )
        return _snapshot(db, bed_or_404(db, bed_id))


@router.delete("/beds/{bed_id}", status_code=204, response_class=Response)
def delete_bed(bed_id: int):
    """Removes the bed with its inspections and watering runs. History events stay."""
    with connect() as db:
        _ = bed_or_404(db, bed_id)
        photos = db.execute(
            "SELECT image_path FROM inspections WHERE bed_id = ? AND image_path IS NOT NULL",
            (bed_id,),
        ).fetchall()
        _ = db.execute("DELETE FROM inspections WHERE bed_id = ?", (bed_id,))
        _ = db.execute("DELETE FROM watering_runs WHERE bed_id = ?", (bed_id,))
        _ = db.execute("DELETE FROM beds WHERE id = ?", (bed_id,))
    for photo in photos:
        (media_dir() / photo["image_path"]).unlink(missing_ok=True)
    return Response(status_code=204)


@router.get("/beds/{bed_id}/readings", response_model=list[BedReading])
def bed_readings(bed_id: int, days: int = Query(7, ge=1, le=90)):
    """Hourly averages from the bed's Caretaker, or every Caretaker for a bed without one."""
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    with connect() as db:
        bed = bed_or_404(db, bed_id)
        rows = db.execute(
            f"""SELECT MIN(received_at) AS ts,
                      AVG(json_extract(reading, '$.air_temperature_c')) AS temp_c,
                      AVG(json_extract(reading, '$.air_humidity_percent')) AS humidity_pct,
                      AVG(json_extract(reading, '$.soil_moisture_pct')) AS moisture_pct,
                      AVG(json_extract(reading, '$.light_lux')) AS light_lux
               FROM readings WHERE received_at >= ? {"AND device_id = ?" if bed.sensor_id else ""}
               GROUP BY substr(received_at, 1, 13) ORDER BY ts""",
            (since, bed.sensor_id) if bed.sensor_id else (since,),
        ).fetchall()
    return [
        BedReading(
            ts=datetime.fromisoformat(r["ts"]),
            moisture_pct=r["moisture_pct"] if bed.sensor_id else None,
            light_lux=r["light_lux"],
            temp_c=r["temp_c"],
            humidity_pct=r["humidity_pct"],
        )
        for r in rows
    ]


@router.get("/beds/{bed_id}/watering", response_model=list[WateringRun])
def bed_watering(bed_id: int, days: int = Query(30, ge=1, le=365)):
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    with connect() as db:
        _ = bed_or_404(db, bed_id)
        rows = db.execute(
            "SELECT * FROM watering_runs WHERE bed_id = ? AND ts >= ? ORDER BY ts DESC",
            (bed_id, since),
        ).fetchall()
    return [WateringRun.model_validate(dict(r)) for r in rows]


@router.post("/water", status_code=202, response_model=WateringRun)
def water(request: WaterRequest):
    """Run the bed's pump. Its Caretaker starts it on its next reading, within seconds."""
    with connect() as db:
        bed = bed_or_404(db, request.bed_id)
        if bed.sensor_id is None or not watering.pump_ready(bed.sensor_id):
            raise HTTPException(
                503,
                "This bed's Caretaker has no pump connected, or isn't reporting.",
            )
        reading = _latest(db, bed.sensor_id)
        run_id = watering.request(
            db,
            bed.id,
            bed.sensor_id,
            request.seconds,
            "manual",
            reading["moisture_pct"] if reading else None,
        )
        row = db.execute(
            "SELECT * FROM watering_runs WHERE id = ?", (run_id,)
        ).fetchone()
    return WateringRun.model_validate(dict(row))


@router.get("/summary", response_model=GardenSummary)
def summary():
    midnight = (
        datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    )
    with connect() as db:
        today = db.execute(
            "SELECT COUNT(*) AS runs, COALESCE(SUM(liters), 0) AS liters FROM watering_runs WHERE ts >= ?",
            (midnight.astimezone(UTC).isoformat(),),
        ).fetchone()
        last = db.execute("SELECT MAX(ts) AS ts FROM inspections").fetchone()
    upcoming = next_flight(load_settings())
    return GardenSummary(
        water_today_l=today["liters"],
        waterings_today=today["runs"],
        last_inspection_at=datetime.fromisoformat(last["ts"]) if last["ts"] else None,
        next_flight=NextFlight(at=upcoming[0], scope=upcoming[1].scope)
        if upcoming
        else None,
    )
