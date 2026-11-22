"""The history log: flights, inspections, watering runs and alerts."""

import csv
import io
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from psycopg import sql
from pydantic import BaseModel

from auth import CurrentUser
from database import Db, connect, garden_or_404

router = APIRouter(prefix="/api", tags=["activity"])

EventType = Literal["inspect", "water", "alert", "flight"]


class HistoryEvent(BaseModel):
    id: int
    ts: datetime
    type: EventType
    bed_id: int | None
    detail: str
    result: str


class EventPage(BaseModel):
    items: list[HistoryEvent]
    next_cursor: str | None


def record_event(
    db: Db,
    garden_id: int,
    type: EventType,
    detail: str,
    result: str,
    bed_id: int | None = None,
):
    """Add a row to the history. Other routers call this inside their own transaction;
    the user it runs as is recorded as the actor."""
    _ = db.execute(
        "INSERT INTO events (garden_id, type, bed_id, detail, result) VALUES (%s, %s, %s, %s, %s)",
        (garden_id, type, bed_id, detail, result),
    )


def _query(
    garden_id: int, type: EventType | None, bed: int | None
) -> tuple[sql.Composed, list[object]]:
    clauses = [sql.SQL("garden_id = %s")]
    params: list[object] = [garden_id]
    if type:
        clauses.append(sql.SQL("type = %s"))
        params.append(type)
    if bed:
        clauses.append(sql.SQL("bed_id = %s"))
        params.append(bed)
    query = sql.SQL(
        "SELECT id, ts, type, bed_id, detail, result FROM events WHERE {} ORDER BY id DESC"
    ).format(sql.SQL(" AND ").join(clauses))
    return query, params


@router.get("/gardens/{garden_id}/events", response_model=EventPage)
def list_events(
    garden_id: int,
    user: CurrentUser,
    type: EventType | None = None,
    bed: int | None = None,
    cursor: str | None = None,
    limit: int = Query(25, ge=1, le=200),
):
    """Newest first. Pass next_cursor back as cursor for the next page."""
    offset = int(cursor) if cursor and cursor.isdigit() else 0
    query, params = _query(garden_id, type, bed)
    with connect(user) as db:
        _ = garden_or_404(db, garden_id)
        rows = db.execute(
            query + sql.SQL(" LIMIT %s OFFSET %s"), (*params, limit + 1, offset)
        ).fetchall()
    items = [HistoryEvent.model_validate(row) for row in rows[:limit]]
    return EventPage(
        items=items, next_cursor=str(offset + limit) if len(rows) > limit else None
    )


@router.get("/gardens/{garden_id}/events.csv", response_class=Response)
def export_events(
    garden_id: int,
    user: CurrentUser,
    type: EventType | None = None,
    bed: int | None = None,
):
    """The whole history (or one type of event, or one bed's) as a CSV download."""
    query, params = _query(garden_id, type, bed)
    with connect(user) as db:
        _ = garden_or_404(db, garden_id)
        rows = db.execute(query, params).fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["ts", "type", "bed_id", "detail", "result"])
    for row in rows:
        writer.writerow(
            [
                row["ts"].isoformat(),
                row["type"],
                row["bed_id"] or "",
                row["detail"],
                row["result"],
            ]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{_file_name(type, bed)}"'
        },
    )


def _file_name(type: EventType | None, bed: int | None) -> str:
    """Such as aerobloom-all-events.csv, or aerobloom-bed-3-water-events.csv."""
    parts = ["aerobloom", *([f"bed-{bed}"] if bed else []), type or "all", "events"]
    return "-".join(parts) + ".csv"
