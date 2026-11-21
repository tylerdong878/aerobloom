"""Scheduled inspection flights: at each active flight's time, in its garden's time zone,
the garden's drone inspects the beds one after another, all of them (scope all) or only
those whose soil is at or near dry (flagged: the dashboard's Watch and Needs water).

A flight that can't go (the garden's drone isn't connected or is already flying, or no bed
is flagged) is recorded in the history and skipped, not made up later; nor is one missed
while the backend was down, unless it comes back within LATE_BY. flight_schedules
.last_flown_on keeps each to once a day.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
from fastapi import HTTPException
from starlette.websockets import WebSocketDisconnect

from database import Db, connect
from routers import drone
from routers.activity import record_event
from routers.garden import FRESH_FOR
from routers.schedule import InspectionFlight, flight_runs_on

CHECK_EVERY_S = 15.0
LATE_BY = timedelta(minutes=10)
WATCH_MARGIN = 5  # % above a bed's threshold it counts as flagged, as on the dashboard

log = logging.getLogger(__name__)


@dataclass
class Due:
    garden_id: int
    flight: InspectionFlight


def due(flight: InspectionFlight, now: datetime, last_flown_on: date | None) -> bool:
    """Whether the flight should start now (now in its garden's time): its time today has
    come, it isn't older than LATE_BY, and it hasn't flown today."""
    if not flight.active or not flight_runs_on(flight, now.date()):
        return False
    hour, minute = (int(part) for part in flight.time.split(":"))
    at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return at <= now < at + LATE_BY and last_flown_on != now.date()


def _take_due() -> list[Due]:
    """The flights due now in every garden, marked as flown today (they fly or are skipped)."""
    found: list[Due] = []
    with connect() as db:
        rows = db.execute(
            """SELECT f.id, f.garden_id, f.time, f.days, f.scope, f.active, f.last_flown_on, g.timezone
               FROM flight_schedules f JOIN gardens g ON g.id = f.garden_id
               WHERE f.active ORDER BY f.garden_id, f.time"""
        ).fetchall()
        for row in rows:
            flight = InspectionFlight(
                id=row["id"], time=row["time"].strftime("%H:%M"), days=row["days"], scope=row["scope"], active=row["active"]
            )
            now = datetime.now(ZoneInfo(row["timezone"]))
            if due(flight, now, row["last_flown_on"]):
                _ = db.execute(
                    "UPDATE flight_schedules SET last_flown_on = %s WHERE id = %s", (now.date(), flight.id)
                )
                found.append(Due(row["garden_id"], flight))
    return found


def beds_for(db: Db, garden_id: int, scope: str) -> list[int]:
    """The beds a flight inspects, in garden-map order."""
    rows = db.execute(
        """SELECT b.id, b.threshold_pct, soil.moisture_pct FROM beds b
           LEFT JOIN LATERAL (
               SELECT moisture_pct FROM soil_readings s
               WHERE s.bed_id = b.id AND s.ts > now() - %s ORDER BY s.ts DESC LIMIT 1
           ) soil ON true
           WHERE b.garden_id = %s ORDER BY b.row, b.col, b.id""",
        (FRESH_FOR, garden_id),
    ).fetchall()
    return [
        row["id"]
        for row in rows
        if scope == "all"
        or row["moisture_pct"] is not None
        and row["moisture_pct"] < row["threshold_pct"] + WATCH_MARGIN
    ]


async def fly(item: Due):
    flight, garden_id = item.flight, item.garden_id
    name = f"Scheduled flight {flight.time}"

    def find_beds() -> list[int]:
        with connect() as db:
            return beds_for(db, garden_id, flight.scope)

    beds = await asyncio.to_thread(find_beds)
    why = drone.flying(garden_id) or (
        None if beds else "no bed needs a look" if flight.scope == "flagged" else "no beds"
    )
    if why is None:
        try:
            await drone.start_tour(garden_id, beds, name, flight.id)
        except HTTPException as error:
            why = str(error.detail)

    def record():
        with connect() as db:
            if why:
                record_event(db, garden_id, "flight", name, f"Skipped: {why}")
            else:
                which = "all beds" if flight.scope == "all" else "flagged beds"
                record_event(db, garden_id, "flight", name, f"Started: {which} ({', '.join(map(str, beds))})")

    await asyncio.to_thread(record)


async def check():
    for item in await asyncio.to_thread(_take_due):
        await fly(item)


async def run():
    """The scheduler, for the app's lifespan."""
    while True:
        try:
            await check()
        # Keep scheduling; the next check tries again
        except (psycopg.Error, ValueError, OSError, RuntimeError, WebSocketDisconnect):
            log.exception("Scheduled flights")
        await asyncio.sleep(CHECK_EVERY_S)
