"""The history log: flights, inspections, watering runs and alerts."""

import csv
import io
import sqlite3
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel

from database import connect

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
    db: sqlite3.Connection,
    type: EventType,
    detail: str,
    result: str,
    bed_id: int | None = None,
):
    """Add a row to the history. Other routers call this inside their own transaction."""
    _ = db.execute(
        "INSERT INTO events (ts, type, bed_id, detail, result) VALUES (?, ?, ?, ?, ?)",
        (datetime.now(UTC).isoformat(), type, bed_id, detail, result),
    )


def _query(type: EventType | None, bed: int | None):
    clauses, params = [], []
    if type:
        clauses.append("type = ?")
        params.append(type)
    if bed:
        clauses.append("bed_id = ?")
        params.append(bed)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return (
        f"SELECT id, ts, type, bed_id, detail, result FROM events {where} ORDER BY id DESC",
        params,
    )


@router.get("/events", response_model=EventPage)
def list_events(
    type: EventType | None = None,
    bed: int | None = None,
    cursor: str | None = None,
    limit: int = Query(25, ge=1, le=200),
):
    """Newest first. Pass next_cursor back as cursor for the next page."""
    offset = int(cursor) if cursor and cursor.isdigit() else 0
    sql, params = _query(type, bed)
    with connect() as db:
        rows = db.execute(
            f"{sql} LIMIT ? OFFSET ?", (*params, limit + 1, offset)
        ).fetchall()
    items = [HistoryEvent.model_validate(dict(row)) for row in rows[:limit]]
    return EventPage(
        items=items, next_cursor=str(offset + limit) if len(rows) > limit else None
    )


@router.get("/events.csv", response_class=Response)
def export_events(type: EventType | None = None):
    """The whole history (or one type of event) as a CSV download."""
    sql, params = _query(type, None)
    with connect() as db:
        rows = db.execute(sql, params).fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["ts", "type", "bed_id", "detail", "result"])
    for row in rows:
        writer.writerow(
            [row["ts"], row["type"], row["bed_id"] or "", row["detail"], row["result"]]
        )
    return Response(
        out.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="aerobloom-{type or "all"}-events.csv"'
        },
    )
