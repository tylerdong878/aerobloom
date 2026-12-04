"""Beds and everything recorded about them: sensor history, inspections and watering."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal, LiteralString

from aerobloom_processing import plant_type
from fastapi import APIRouter, HTTPException, Query, Response
from psycopg import sql
from psycopg.rows import DictRow
from pydantic import BaseModel, ConfigDict, Field, computed_field

import storage
import watering
from auth import CurrentUser
from database import Db, connect
from routers.plants import PlantKey
from routers.schedule import garden_zone, load_settings, next_flight

router = APIRouter(prefix="/api", tags=["garden"])

GRID_COLUMNS = 3
# Readings older than this aren't shown as "now".
FRESH_FOR = timedelta(hours=1)
# Files that belong to a bed alone, deleted with it. Flight videos stay with their flight.
BED_MEDIA = ("upload", "bed_photo", "bed_clip")


class BedFields(BaseModel):
    # Defaults only apply to what's sent; responses always have every field, and the
    # generated TypeScript types say so.
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    plant: PlantKey  # what grows here, which decides how its photos are analysed
    planted_on: date | None = None
    plant_count: int = Field(1, ge=1, le=99)
    threshold_pct: int = Field(30, ge=5, le=80)
    water_seconds: int = Field(40, ge=1, le=120)
    auto_water: bool = False
    # The drone waypoint saved next to this bed, e.g. "bed_1"
    waypoint: str | None = Field(None, max_length=40)
    # The ArUco marker at the bed; unique in the garden
    marker_id: int | None = Field(None, ge=0, le=999)
    # The garden's Caretaker in this bed, for its soil moisture and pump
    device_id: str | None = Field(None, max_length=64)


class BedUpdate(BaseModel):
    plant: PlantKey | None = None
    planted_on: date | None = None
    plant_count: int | None = Field(None, ge=1, le=99)
    threshold_pct: int | None = Field(None, ge=5, le=80)
    water_seconds: int | None = Field(None, ge=1, le=120)
    auto_water: bool | None = None
    waypoint: str | None = Field(None, max_length=40)
    marker_id: int | None = Field(None, ge=0, le=999)
    device_id: str | None = Field(None, max_length=64)


class Bed(BedFields):
    id: int
    garden_id: int
    row: int
    col: int
    x_m: float | None
    y_m: float | None

    @computed_field
    @property
    def plant_name(self) -> str:
        """The plant type's name, such as "Tomato", for showing the bed."""
        return plant_type(self.plant).name


class BedSnapshot(Bed):
    """A bed with its latest readings, as the dashboard shows it."""

    moisture_pct: float | None
    light_lux: float | None
    temp_c: float | None
    humidity_pct: float | None
    inspected_at: datetime | None
    photo_url: str | None  # the latest inspection photo, for the map tile
    pump_ready: bool  # its Caretaker has a pump and reported in the last 30 s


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
    seconds: int = Field(ge=1, le=120)


class NextFlight(BaseModel):
    at: datetime
    scope: Literal["all", "flagged"]


class GardenSummary(BaseModel):
    water_today_l: float
    waterings_today: int
    last_inspection_at: datetime | None
    next_flight: NextFlight | None


def bed_or_404(db: Db, bed_id: int) -> Bed:
    """The bed, if it's in one of the user's gardens."""
    row = db.execute("SELECT * FROM beds WHERE id = %s", (bed_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Bed {bed_id} not found")
    return Bed.model_validate(row)


# Each bed with its latest soil moisture, the garden's latest air reading (one Caretaker
# for the whole garden), and its latest inspection and photo.
_SNAPSHOTS = """
    SELECT b.*, soil.moisture_pct, air.temp_c, air.humidity_pct, air.light_lux,
           latest.ts AS inspected_at, photo.storage_path AS photo_path, d.pump_seen_at
    FROM beds b
    LEFT JOIN devices d ON d.id = b.device_id AND d.garden_id = b.garden_id
    LEFT JOIN LATERAL (
        SELECT moisture_pct FROM soil_readings s
        WHERE s.bed_id = b.id AND s.ts > now() - %(fresh)s ORDER BY s.ts DESC LIMIT 1
    ) soil ON true
    LEFT JOIN LATERAL (
        SELECT air_temperature_c AS temp_c, air_humidity_percent AS humidity_pct, light_lux
        FROM readings r
        WHERE r.garden_id = b.garden_id AND r.ts > now() - %(fresh)s ORDER BY r.ts DESC LIMIT 1
    ) air ON true
    LEFT JOIN LATERAL (
        SELECT ts FROM inspections i WHERE i.bed_id = b.id ORDER BY i.ts DESC LIMIT 1
    ) latest ON true
    LEFT JOIN LATERAL (
        SELECT m.storage_path FROM inspections i JOIN media m ON m.id = i.media_id
        WHERE i.bed_id = b.id AND m.uploaded_at IS NOT NULL ORDER BY i.ts DESC LIMIT 1
    ) photo ON true
"""


def _snapshot_rows(db: Db, where: LiteralString, params: dict[str, Any]) -> list[DictRow]:
    return db.execute(
        f"{_SNAPSHOTS} WHERE {where} ORDER BY b.row, b.col, b.id",
        {**params, "fresh": FRESH_FOR},
    ).fetchall()


def _snapshot_row(db: Db, bed_id: int) -> DictRow:
    found = _snapshot_rows(db, "b.id = %(bed)s", {"bed": bed_id})
    if not found:
        raise HTTPException(404, f"Bed {bed_id} not found")
    return found[0]


def _with_photos(rows: list[DictRow]) -> list[BedSnapshot]:
    """The snapshots, with a signed URL for each bed's photo. Call it after the database
    transaction ends: signing is a request to Supabase Storage, and a pooled connection
    shouldn't wait on it."""
    urls = storage.signed_urls([row["photo_path"] for row in rows if row["photo_path"]])
    return [
        BedSnapshot.model_validate(
            {
                **row,
                "photo_url": urls.get(row["photo_path"]),
                "pump_ready": watering.pump_ready(row["pump_seen_at"]),
            }
        )
        for row in rows
    ]


@router.get("/gardens/{garden_id}/beds", response_model=list[BedSnapshot])
def list_beds(garden_id: int, user: CurrentUser):
    with connect(user) as db:
        _ = garden_zone(db, garden_id)  # 404 unless the user is in it
        rows = _snapshot_rows(db, "b.garden_id = %(garden)s", {"garden": garden_id})
    return _with_photos(rows)


@router.post("/gardens/{garden_id}/beds", status_code=201, response_model=BedSnapshot)
def create_bed(garden_id: int, fields: BedFields, user: CurrentUser):
    """Add a bed in the first free spot of the garden map."""
    with connect(user) as db:
        _ = garden_zone(db, garden_id)
        taken = {
            (r["row"], r["col"])
            for r in db.execute(
                "SELECT row, col FROM beds WHERE garden_id = %s", (garden_id,)
            )
        }
        slot = next(
            i for i in range(len(taken) + 1) if divmod(i, GRID_COLUMNS) not in taken
        )
        row, col = divmod(slot, GRID_COLUMNS)
        _check_marker(db, garden_id, fields.marker_id, None)
        _check_device(db, garden_id, fields.device_id)
        created = db.execute(
            """INSERT INTO beds (garden_id, plant, planted_on, plant_count, threshold_pct, water_seconds,
                                 auto_water, waypoint, marker_id, device_id, row, col)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (
                garden_id,
                fields.plant,
                fields.planted_on,
                fields.plant_count,
                fields.threshold_pct,
                fields.water_seconds,
                fields.auto_water,
                fields.waypoint or None,
                fields.marker_id,
                fields.device_id or None,
                row,
                col,
            ),
        ).fetchone()
        assert created is not None
        row = _snapshot_row(db, created["id"])
    return _with_photos([row])[0]


def _check_device(db: Db, garden_id: int, device_id: str | None):
    """A bed's Caretaker has to be one paired with its garden."""
    if not device_id:
        return
    found = db.execute(
        "SELECT kind FROM devices WHERE id = %s AND garden_id = %s", (device_id, garden_id)
    ).fetchone()
    if found is None or found["kind"] != "caretaker":
        raise HTTPException(422, f"There's no Caretaker {device_id} in this garden.")


def _check_marker(db: Db, garden_id: int, marker_id: int | None, bed_id: int | None):
    if marker_id is None:
        return
    other = db.execute(
        "SELECT id FROM beds WHERE garden_id = %s AND marker_id = %s AND id IS DISTINCT FROM %s",
        (garden_id, marker_id, bed_id),
    ).fetchone()
    if other is not None:
        raise HTTPException(409, f"Marker {marker_id} is already on Bed {other['id']}.")


@router.get("/beds/{bed_id}", response_model=BedSnapshot)
def get_bed(bed_id: int, user: CurrentUser):
    with connect(user) as db:
        row = _snapshot_row(db, bed_id)
    return _with_photos([row])[0]


@router.patch("/beds/{bed_id}", response_model=BedSnapshot)
def update_bed(bed_id: int, update: BedUpdate, user: CurrentUser):
    changes = update.model_dump(exclude_unset=True)
    with connect(user) as db:
        bed = bed_or_404(db, bed_id)
        if changes:
            if "waypoint" in changes:
                changes["waypoint"] = changes["waypoint"] or None
            if "marker_id" in changes:
                _check_marker(db, bed.garden_id, changes["marker_id"], bed_id)
            if "device_id" in changes:
                changes["device_id"] = changes["device_id"] or None
                _check_device(db, bed.garden_id, changes["device_id"])
            columns = sql.SQL(", ").join(
                sql.SQL("{} = %s").format(sql.Identifier(name)) for name in changes
            )
            _ = db.execute(
                sql.SQL("UPDATE beds SET {} WHERE id = %s").format(columns),
                (*changes.values(), bed_id),
            )
        row = _snapshot_row(db, bed_id)
    return _with_photos([row])[0]


@router.delete("/beds/{bed_id}", status_code=204, response_class=Response)
def delete_bed(bed_id: int, user: CurrentUser):
    """Removes the bed with its photos, inspections and watering runs. History events stay."""
    with connect(user) as db:
        _ = bed_or_404(db, bed_id)
        photos = db.execute(
            "DELETE FROM media WHERE bed_id = %s AND kind = ANY(%s) RETURNING storage_path",
            (bed_id, list(BED_MEDIA)),
        ).fetchall()
        _ = db.execute("DELETE FROM beds WHERE id = %s", (bed_id,))
    storage.remove([photo["storage_path"] for photo in photos])
    return Response(status_code=204)


@router.get("/beds/{bed_id}/readings", response_model=list[BedReading])
def bed_readings(
    bed_id: int,
    user: CurrentUser,
    days: int = Query(7, ge=1, le=180),
    hours: int | None = Query(None, ge=1, le=24),
):
    """Averages: hourly over days, or, with hours instead of days, a minute each over an hour
    and 15 minutes over more, so a short range still has points to draw. Air comes from the
    garden's Caretaker, so every bed in it shares it."""
    span = timedelta(hours=hours) if hours else timedelta(days=days)
    step = timedelta(hours=1) if not hours else timedelta(minutes=1 if hours == 1 else 15)
    since = datetime.now(UTC) - span
    with connect(user) as db:
        bed = bed_or_404(db, bed_id)
        rows = db.execute(
            """WITH air AS (
                   SELECT date_bin(%(step)s, ts, %(origin)s) AS bin, avg(light_lux) AS light_lux,
                          avg(air_temperature_c) AS temp_c, avg(air_humidity_percent) AS humidity_pct
                   FROM readings WHERE garden_id = %(garden)s AND ts >= %(since)s GROUP BY 1
               ), soil AS (
                   SELECT date_bin(%(step)s, ts, %(origin)s) AS bin, avg(moisture_pct) AS moisture_pct
                   FROM soil_readings WHERE bed_id = %(bed)s AND ts >= %(since)s GROUP BY 1
               )
               SELECT bin AS ts, soil.moisture_pct, air.light_lux, air.temp_c, air.humidity_pct
               FROM air FULL JOIN soil USING (bin) ORDER BY bin""",
            {
                "garden": bed.garden_id,
                "bed": bed_id,
                "since": since,
                "step": step,
                # On the hour, as date_trunc('hour') had it
                "origin": datetime(2000, 1, 1, tzinfo=UTC),
            },
        ).fetchall()
    return [BedReading.model_validate(row) for row in rows]


@router.get("/beds/{bed_id}/watering", response_model=list[WateringRun])
def bed_watering(bed_id: int, user: CurrentUser, days: int = Query(30, ge=1, le=365)):
    since = datetime.now(UTC) - timedelta(days=days)
    with connect(user) as db:
        _ = bed_or_404(db, bed_id)
        rows = db.execute(
            "SELECT * FROM watering_runs WHERE bed_id = %s AND ts >= %s ORDER BY ts DESC",
            (bed_id, since),
        ).fetchall()
    return [WateringRun.model_validate(row) for row in rows]


@router.post("/water", status_code=202, response_model=WateringRun)
def water(request: WaterRequest, user: CurrentUser):
    """Water one bed now, by hand: its Caretaker runs the pump with its next reading, within
    a few seconds. Refused unless the bed has a Caretaker whose pump is reporting."""
    with connect(user) as db:
        row = _snapshot_row(db, request.bed_id)  # 404 unless it's in one of the user's gardens
    if not row["device_id"] or not watering.pump_ready(row["pump_seen_at"]):
        raise HTTPException(503, "This bed's Caretaker has no pump connected, or isn't reporting.")
    # Members only read the watering history, so the run is recorded as the backend, for them
    with connect() as db:
        run = watering.request(
            db,
            row,
            request.seconds,
            "manual",
            row["moisture_pct"],
            watering.garden_today(db, row["garden_id"]),
            requested_by=user.id,
        )
    return WateringRun.model_validate(run)


@router.get("/gardens/{garden_id}/summary", response_model=GardenSummary)
def summary(garden_id: int, user: CurrentUser):
    with connect(user) as db:
        zone = garden_zone(db, garden_id)
        midnight = datetime.combine(datetime.now(zone).date(), time(), zone)
        today = db.execute(
            """SELECT count(*) AS runs, coalesce(sum(liters), 0) AS liters
               FROM watering_runs WHERE garden_id = %s AND ts >= %s""",
            (garden_id, midnight),
        ).fetchone()
        last = db.execute(
            "SELECT max(ts) AS ts FROM inspections WHERE garden_id = %s", (garden_id,)
        ).fetchone()
        upcoming = next_flight(load_settings(db, garden_id), zone)
    assert today is not None and last is not None
    return GardenSummary(
        water_today_l=today["liters"],
        waterings_today=today["runs"],
        last_inspection_at=last["ts"],
        next_flight=NextFlight(at=upcoming[0], scope=upcoming[1].scope)
        if upcoming
        else None,
    )
