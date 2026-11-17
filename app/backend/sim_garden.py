"""The simulator's garden as dashboard beds (AEROBLOOM_SIM=1).

The drone sim (sim/ and drone/ros2_ws/src/aerobloom_sim) has five raised beds with an
AprilTag sign each, plant_1 to plant_5 in aerobloom_sim/config/tag_roles.yaml, whose
bed_id is 1 to 5. A fresh sim database gets these beds in that order, so the ids line up.
"""

from database import SIM, connect
from routers.garden import GRID_COLUMNS

# (crop, plant count) as sim/src/sim/world.py builds them
BEDS = [
    ("flower", 12),
    ("tomato", 12),
    ("lettuce", 12),
    ("tomato", 14),
    ("lettuce", 10),
]


def seed():
    """Add the sim beds to an empty sim database."""
    if not SIM:
        return
    with connect() as db:
        if db.execute("SELECT 1 FROM beds LIMIT 1").fetchone():
            return
        for i, (crop, count) in enumerate(BEDS):
            row, col = divmod(i, GRID_COLUMNS)
            _ = db.execute(
                """INSERT INTO beds (id, crop, plant_count, threshold_pct, water_seconds, auto_water, waypoint, row, col)
                   VALUES (?, ?, ?, 30, 40, 0, ?, ?, ?)""",
                (i + 1, crop, count, f"plant_{i + 1}", row, col),
            )
