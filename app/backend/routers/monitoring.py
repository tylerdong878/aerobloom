"""Sensor readings from the Caretaker ESP32 (monitoring/firmware)."""

import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api/monitoring", tags=["monitoring"])

# Override with the MONITORING_DB environment variable.
DEFAULT_DB_PATH = Path(__file__).parent.parent / "monitoring.db"


class Reading(BaseModel):
    """One set of measurements, as the ESP32 sends it every few seconds."""

    device_id: str
    uptime_ms: int
    # AS7341 spectral channels, raw counts
    light_415nm: int
    light_445nm: int
    light_480nm: int
    light_515nm: int
    light_555nm: int
    light_590nm: int
    light_630nm: int
    light_680nm: int
    light_clear: int
    light_nir: int
    # BME280
    air_temperature_c: float
    air_humidity_percent: float
    air_pressure_hpa: float


class StoredReading(BaseModel):
    id: int
    received_at: datetime
    reading: Reading


@contextmanager
def connect() -> Generator[sqlite3.Connection]:
    """A connection that commits on success, rolls back on error, and always closes."""
    db = sqlite3.connect(os.environ.get("MONITORING_DB", DEFAULT_DB_PATH))
    try:
        with db:
            yield db
    finally:
        db.close()


def create_tables():
    """Run once at startup; see the lifespan in main.py."""
    with connect() as db:
        _ = db.execute("""
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                received_at TEXT NOT NULL,
                reading TEXT NOT NULL
            )
        """)


@router.post("/readings", status_code=201, response_model=StoredReading)
def save_reading(reading: Reading):
    """Store one reading. The ESP32 calls this; see API_URL in monitoring/firmware/include/secrets.h."""
    received_at = datetime.now(UTC)
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO readings (device_id, received_at, reading) VALUES (?, ?, ?)",
            (reading.device_id, received_at.isoformat(), reading.model_dump_json()),
        )
        row_id = cursor.lastrowid
    assert row_id is not None
    return StoredReading(id=row_id, received_at=received_at, reading=reading)


@router.get("/readings/latest", response_model=StoredReading | None)
def latest_reading():
    """The most recent reading, or null before the ESP32 has sent any."""
    with connect() as db:
        row: tuple[int, str, str] | None = db.execute(
            "SELECT id, received_at, reading FROM readings ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return None
    row_id, received_at, reading = row
    return StoredReading(
        id=row_id,
        received_at=datetime.fromisoformat(received_at),
        reading=Reading.model_validate_json(reading),
    )
