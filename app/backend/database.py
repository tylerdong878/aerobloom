"""The SQLite database shared by every router."""

import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

# Override with the MONITORING_DB environment variable.
DEFAULT_DB_PATH = Path(__file__).parent / "monitoring.db"


@contextmanager
def connect() -> Generator[sqlite3.Connection]:
    """A connection that commits on success, rolls back on error, and always closes."""
    db = sqlite3.connect(os.environ.get("MONITORING_DB", DEFAULT_DB_PATH))
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def create_tables():
    """Run once at startup; see the lifespan in main.py."""
    with connect() as db:
        _ = db.executescript("""
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                received_at TEXT NOT NULL,
                reading TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS beds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                crop TEXT NOT NULL,
                planted_on TEXT,
                plant_count INTEGER NOT NULL,
                threshold_pct INTEGER NOT NULL,
                water_seconds INTEGER NOT NULL,
                auto_water INTEGER NOT NULL,
                waypoint TEXT,
                row INTEGER NOT NULL,
                col INTEGER NOT NULL,
                x_m REAL,
                y_m REAL
            );
            CREATE TABLE IF NOT EXISTS inspections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bed_id INTEGER NOT NULL REFERENCES beds(id) ON DELETE CASCADE,
                mission_id INTEGER,
                ts TEXT NOT NULL,
                stress REAL NOT NULL,
                image_path TEXT
            );
            CREATE TABLE IF NOT EXISTS watering_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bed_id INTEGER NOT NULL REFERENCES beds(id) ON DELETE CASCADE,
                ts TEXT NOT NULL,
                trigger TEXT NOT NULL,
                seconds INTEGER NOT NULL,
                liters REAL NOT NULL,
                moisture_before REAL,
                moisture_after REAL
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                type TEXT NOT NULL,
                bed_id INTEGER,
                detail TEXT NOT NULL,
                result TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
