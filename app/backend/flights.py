"""Scheduled inspection flights: at each active flight's time the drone inspects the beds
one after another, all of them (scope all) or only those whose soil is at or near dry
(flagged: the dashboard's Watch and Needs water). Times are the backend's local clock.

A flight that can't go (the drone isn't connected or is already flying, or no bed is
flagged) is recorded in the history and skipped, not made up later; nor is one missed
while the backend was down, unless it comes back within LATE_BY.
"""

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta

from fastapi import HTTPException, WebSocketDisconnect

from database import connect
from routers import drone, garden
from routers.activity import record_event
from routers.schedule import InspectionFlight, flight_runs_on, load_settings

CHECK_EVERY_S = 15.0
LATE_BY = timedelta(minutes=10)
WATCH_MARGIN = 5  # % above a bed's threshold it counts as flagged, as on the dashboard


def due(flight: InspectionFlight, now: datetime, flown: dict[str, str]) -> bool:
    """Whether the flight should start now: its time today has come, it isn't older than
    LATE_BY, and it hasn't flown today."""
    if not flight.active or not flight_runs_on(flight, now.date()):
        return False
    hour, minute = (int(x) for x in flight.time.split(":"))
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return (
        at <= now < at + LATE_BY and flown.get(str(flight.id)) != now.date().isoformat()
    )


def beds_for(scope: str) -> list[int]:
    """The beds a flight inspects, in garden order."""
    return [
        bed.id
        for bed in garden.list_beds()
        if scope == "all"
        or bed.moisture_pct is not None
        and bed.moisture_pct < bed.threshold_pct + WATCH_MARGIN
    ]


def _flown() -> dict[str, str]:
    """Flight id -> the local date it last flew (or was skipped)."""
    with connect() as db:
        row = db.execute(
            "SELECT value FROM settings WHERE key = 'flights_flown'"
        ).fetchone()
    return json.loads(row["value"]) if row else {}


def _mark(flight: InspectionFlight, now: datetime, flown: dict[str, str]):
    flown[str(flight.id)] = now.date().isoformat()
    with connect() as db:
        _ = db.execute(
            """INSERT INTO settings (key, value) VALUES ('flights_flown', ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (json.dumps(flown),),
        )


async def fly(flight: InspectionFlight):
    name = f"Scheduled flight {flight.time}"
    beds = beds_for(flight.scope)
    why = drone.flying() or (
        None
        if beds
        else "no bed needs a look"
        if flight.scope == "flagged"
        else "no beds"
    )
    if why is None:
        try:
            await drone.start_tour(beds, name)
        except HTTPException as error:
            why = str(error.detail)
    with connect() as db:
        if why:
            record_event(db, "flight", name, f"Skipped: {why}")
        else:
            which = "all beds" if flight.scope == "all" else "flagged beds"
            record_event(
                db, "flight", name, f"Started: {which} ({', '.join(map(str, beds))})"
            )


async def check(now: datetime | None = None):
    now = now or datetime.now().astimezone()
    flown = _flown()
    for flight in load_settings().flights:
        if due(flight, now, flown):
            _mark(flight, now, flown)
            await fly(flight)


async def run():
    """The scheduler, for the app's lifespan."""
    while True:
        try:
            await check()
        # Keep scheduling; the next check tries again
        except (
            sqlite3.Error,
            ValueError,
            OSError,
            RuntimeError,
            WebSocketDisconnect,
        ) as error:
            print(f"Scheduled flights: {error!r}")
        await asyncio.sleep(CHECK_EVERY_S)
