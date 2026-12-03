"""Watering mode, rules and inspection flight times, one set per garden."""

from datetime import date, datetime, time, timedelta, tzinfo
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from auth import CurrentUser
from database import Db, connect, garden_or_404, require_owner

router = APIRouter(prefix="/api", tags=["schedule"])

Days = Literal["daily", "weekdays", "weekends"]
# A time of day in the garden's time zone, "07:30"
Clock = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
# Defaults only apply to what's sent; responses always have every field, and the
# generated TypeScript types say so.
DEFAULTS_IN_RESPONSES = ConfigDict(json_schema_serialization_defaults_required=True)


class Rules(BaseModel):
    model_config = DEFAULTS_IN_RESPONSES

    # A rule that's off keeps its values for when it's turned back on
    quiet_hours_on: bool = True
    quiet_start: Clock = "22:00"
    quiet_end: Clock = "06:00"
    max_runs_on: bool = True
    max_runs_per_day: int = Field(default=3, ge=1, le=10)


class FixedTimes(BaseModel):
    model_config = DEFAULTS_IN_RESPONSES

    time: Clock = "07:00"
    # 0 is Sunday, like JavaScript's Date.getDay()
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(
        default_factory=lambda: [1, 3, 5]
    )


class InspectionFlight(BaseModel):
    id: int  # new flights can use any number not already taken; they get a real id on save
    time: Clock
    days: Days
    scope: Literal["all", "flagged"]
    active: bool


class ScheduleSettings(BaseModel):
    model_config = DEFAULTS_IN_RESPONSES

    mode: Literal["smart", "fixed"] = "smart"
    rules: Rules = Field(default_factory=lambda: Rules())
    fixed: FixedTimes = Field(default_factory=lambda: FixedTimes())
    flights: list[InspectionFlight] = Field(default_factory=list)


class WeekCell(BaseModel):
    bed_id: int
    date: date
    time: str
    kind: Literal["done", "planned", "drone"]


class Schedule(ScheduleSettings):
    week_start: date
    week: list[WeekCell]


class ScheduleUpdate(BaseModel):
    mode: Literal["smart", "fixed"] | None = None
    rules: Rules | None = None
    fixed: FixedTimes | None = None
    flights: list[InspectionFlight] | None = None


def _hhmm(value: time) -> str:
    return value.strftime("%H:%M")


def garden_zone(db: Db, garden_id: int) -> ZoneInfo:
    """The garden's time zone, if the user is in it."""
    return ZoneInfo(garden_or_404(db, garden_id)["timezone"])


def load_settings(db: Db, garden_id: int) -> ScheduleSettings:
    row = db.execute(
        "SELECT * FROM watering_settings WHERE garden_id = %s", (garden_id,)
    ).fetchone()
    flights = db.execute(
        "SELECT id, time, days, scope, active FROM flight_schedules WHERE garden_id = %s ORDER BY time, id",
        (garden_id,),
    ).fetchall()
    settings = ScheduleSettings(
        flights=[
            InspectionFlight.model_validate({**flight, "time": _hhmm(flight["time"])})
            for flight in flights
        ]
    )
    if row is not None:
        settings.mode = row["mode"]
        settings.rules = Rules(
            quiet_hours_on=row["quiet_hours_on"],
            quiet_start=_hhmm(row["quiet_start"]),
            quiet_end=_hhmm(row["quiet_end"]),
            max_runs_on=row["max_runs_on"],
            max_runs_per_day=row["max_runs_per_day"],
        )
        settings.fixed = FixedTimes(
            time=_hhmm(row["fixed_time"]), days=row["fixed_days"]
        )
    return settings


def _js_weekday(day: date) -> int:
    return (day.weekday() + 1) % 7


def flight_runs_on(flight: InspectionFlight, day: date) -> bool:
    weekday = _js_weekday(day)
    if flight.days == "weekdays":
        return 1 <= weekday <= 5
    if flight.days == "weekends":
        return weekday in (0, 6)
    return True


def next_flight(
    settings: ScheduleSettings, zone: tzinfo
) -> tuple[datetime, InspectionFlight] | None:
    """The next active inspection flight, in the garden's time."""
    now = datetime.now(zone)
    best: tuple[datetime, InspectionFlight] | None = None
    for flight in settings.flights:
        if not flight.active:
            continue
        hour, minute = (int(x) for x in flight.time.split(":"))
        for ahead in range(8):
            day = now.date() + timedelta(days=ahead)
            at = datetime.combine(day, time(hour, minute), zone)
            if at > now and flight_runs_on(flight, day):
                if best is None or at < best[0]:
                    best = (at, flight)
                break
    return best


def _week(
    db: Db, garden_id: int, settings: ScheduleSettings, zone: tzinfo
) -> tuple[date, list[WeekCell]]:
    today = datetime.now(zone).date()
    monday = today - timedelta(days=today.weekday())
    start = datetime.combine(monday, time(), zone)
    cells: list[WeekCell] = []
    runs = db.execute(
        "SELECT bed_id, ts, trigger FROM watering_runs WHERE garden_id = %s AND ts >= %s ORDER BY ts",
        (garden_id, start),
    ).fetchall()
    bed_ids = [
        row["id"]
        for row in db.execute(
            "SELECT id FROM beds WHERE garden_id = %s ORDER BY id", (garden_id,)
        )
    ]
    for run in runs:
        local = run["ts"].astimezone(zone)
        cells.append(
            WeekCell(
                bed_id=run["bed_id"],
                date=local.date(),
                time=local.strftime("%H:%M"),
                kind="drone" if run["trigger"] == "drone" else "done",
            )
        )
    # Smart mode plans from soil moisture, which isn't wired yet, so only fixed times are planned.
    if settings.mode == "fixed":
        for offset in range(7):
            day = monday + timedelta(days=offset)
            if day > today and _js_weekday(day) in settings.fixed.days:
                cells.extend(
                    WeekCell(
                        bed_id=b, date=day, time=settings.fixed.time, kind="planned"
                    )
                    for b in bed_ids
                )
    return monday, cells


@router.get("/gardens/{garden_id}/schedule", response_model=Schedule)
def get_schedule(garden_id: int, user: CurrentUser):
    with connect(user) as db:
        zone = garden_zone(db, garden_id)
        settings = load_settings(db, garden_id)
        week_start, week = _week(db, garden_id, settings, zone)
    return Schedule(**settings.model_dump(), week_start=week_start, week=week)


@router.put("/gardens/{garden_id}/schedule", response_model=Schedule)
def update_schedule(garden_id: int, update: ScheduleUpdate, user: CurrentUser):
    """Owners only. flights, when given, replaces the whole list."""
    with connect(user) as db:
        require_owner(db, garden_id, "change the schedule")
        merged = {
            **load_settings(db, garden_id).model_dump(),
            **update.model_dump(exclude_none=True),
        }
        settings = ScheduleSettings.model_validate(merged)
        _ = db.execute(
            """UPDATE watering_settings
               SET mode = %s, quiet_hours_on = %s, quiet_start = %s, quiet_end = %s,
                   max_runs_on = %s, max_runs_per_day = %s, fixed_time = %s, fixed_days = %s,
                   updated_by = auth.uid(), updated_at = now()
               WHERE garden_id = %s""",
            (
                settings.mode,
                settings.rules.quiet_hours_on,
                settings.rules.quiet_start,
                settings.rules.quiet_end,
                settings.rules.max_runs_on,
                settings.rules.max_runs_per_day,
                settings.fixed.time,
                sorted(set(settings.fixed.days)),
                garden_id,
            ),
        )
        if update.flights is not None:
            _save_flights(db, garden_id, update.flights)
    return get_schedule(garden_id, user)


def _save_flights(db: Db, garden_id: int, flights: list[InspectionFlight]):
    existing = {
        row["id"]
        for row in db.execute(
            "SELECT id FROM flight_schedules WHERE garden_id = %s", (garden_id,)
        )
    }
    kept = [flight.id for flight in flights if flight.id in existing]
    _ = db.execute(
        "DELETE FROM flight_schedules WHERE garden_id = %s AND NOT (id = ANY(%s))",
        (garden_id, kept),
    )
    for flight in flights:
        values = (flight.time, flight.days, flight.scope, flight.active)
        if flight.id in existing:
            _ = db.execute(
                "UPDATE flight_schedules SET time = %s, days = %s, scope = %s, active = %s WHERE id = %s",
                (*values, flight.id),
            )
        else:
            _ = db.execute(
                "INSERT INTO flight_schedules (garden_id, time, days, scope, active) VALUES (%s, %s, %s, %s, %s)",
                (garden_id, *values),
            )
