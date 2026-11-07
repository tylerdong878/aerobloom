"""Watering mode, rules and inspection flight times."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from database import connect

router = APIRouter(prefix="/api", tags=["schedule"])

Days = Literal["daily", "weekdays", "weekends"]


class Rules(BaseModel):
    drone_flag_watering: bool = True
    drone_flag_stress: float = Field(default=0.7, ge=0, le=1)
    quiet_start: str = "22:00"
    quiet_end: str = "06:00"
    max_runs_per_day: int = Field(default=3, ge=1, le=10)


class FixedTimes(BaseModel):
    time: str = "07:00"
    # 0 is Sunday, like JavaScript's Date.getDay()
    days: list[int] = Field(default_factory=lambda: [1, 3, 5])


class InspectionFlight(BaseModel):
    id: int
    time: str
    days: Days
    scope: Literal["all", "flagged"]
    active: bool


class ScheduleSettings(BaseModel):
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


def load_settings() -> ScheduleSettings:
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = 'schedule'").fetchone()
    return (
        ScheduleSettings.model_validate_json(row["value"])
        if row
        else ScheduleSettings()
    )


def _js_weekday(day: date) -> int:
    return (day.weekday() + 1) % 7


def flight_runs_on(flight: InspectionFlight, day: date) -> bool:
    weekday = _js_weekday(day)
    if flight.days == "weekdays":
        return 1 <= weekday <= 5
    if flight.days == "weekends":
        return weekday in (0, 6)
    return True


def next_flight(settings: ScheduleSettings) -> tuple[datetime, InspectionFlight] | None:
    """The next active inspection flight, in local time."""
    now = datetime.now().astimezone()
    best: tuple[datetime, InspectionFlight] | None = None
    for flight in settings.flights:
        if not flight.active:
            continue
        hour, minute = (int(x) for x in flight.time.split(":"))
        for ahead in range(8):
            day = now.date() + timedelta(days=ahead)
            at = now.replace(
                year=day.year,
                month=day.month,
                day=day.day,
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )
            if at > now and flight_runs_on(flight, day):
                if best is None or at < best[0]:
                    best = (at, flight)
                break
    return best


def _week(settings: ScheduleSettings) -> tuple[date, list[WeekCell]]:
    today = datetime.now().astimezone().date()
    monday = today - timedelta(days=today.weekday())
    start = datetime.combine(monday, datetime.min.time()).astimezone()
    cells: list[WeekCell] = []
    with connect() as db:
        runs = db.execute(
            "SELECT bed_id, ts, trigger FROM watering_runs WHERE ts >= ? ORDER BY ts",
            (start.astimezone(UTC).isoformat(),),
        ).fetchall()
        bed_ids = [row["id"] for row in db.execute("SELECT id FROM beds ORDER BY id")]
    for run in runs:
        local = datetime.fromisoformat(run["ts"]).astimezone()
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


@router.get("/schedule", response_model=Schedule)
def get_schedule():
    settings = load_settings()
    week_start, week = _week(settings)
    return Schedule(**settings.model_dump(), week_start=week_start, week=week)


@router.put("/schedule", response_model=Schedule)
def update_schedule(update: ScheduleUpdate):
    merged = {**load_settings().model_dump(), **update.model_dump(exclude_none=True)}
    settings = ScheduleSettings.model_validate(merged)
    with connect() as db:
        _ = db.execute(
            "INSERT INTO settings (key, value) VALUES ('schedule', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (settings.model_dump_json(),),
        )
    return get_schedule()
