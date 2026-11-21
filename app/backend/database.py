"""The SQLite database and photo folder shared by every router."""

import os
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

# AEROBLOOM_SIM=1: the dashboard runs on the drone simulator's garden (sim_garden.py), with
# its own database and photos so nothing simulated mixes with real data.
SIM = os.environ.get("AEROBLOOM_SIM") == "1"
# Override with the MONITORING_DB environment variable.
DEFAULT_DB_PATH = Path(__file__).parent / ("sim.db" if SIM else "monitoring.db")
# Inspection photos; override with MEDIA_DIR. The database stores paths relative to it.
DEFAULT_MEDIA_DIR = Path(__file__).parent / ("media-sim" if SIM else "media")

# Columns added after a table was first released, so older databases get them too.
ADDED_COLUMNS = {
    "beds": {
        "sensor_id": "TEXT",  # device_id of the Caretaker that measures and waters it
    },
    "watering_runs": {
        "local_day": "TEXT",  # the Caretaker's own date, for runs-per-day limits
    },
    "inspections": {
        "plant_count": "INTEGER",
        "plants": "TEXT",  # JSON: each plant's outline and confidence
        "width": "INTEGER",
        "height": "INTEGER",
        "source": "TEXT",  # the photo's original file name
    },
}
# Columns that are no longer used, dropped from older databases.
DROPPED_COLUMNS = {
    "inspections": ["stress"],  # the leaf-colour stress score, removed
}


def media_dir() -> Path:
    return Path(os.environ.get("MEDIA_DIR", DEFAULT_MEDIA_DIR))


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
                image_path TEXT,
                plant_count INTEGER,
                plants TEXT,
                width INTEGER,
                height INTEGER,
                source TEXT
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
        for table, columns in ADDED_COLUMNS.items():
            have = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in have:
                    _ = db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        for table, names in DROPPED_COLUMNS.items():
            have = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            for name in names:
                if name in have:
                    _ = db.execute(f"ALTER TABLE {table} DROP COLUMN {name}")
