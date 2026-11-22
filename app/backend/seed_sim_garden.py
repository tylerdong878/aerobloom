"""Make (or refresh) the simulator's garden for someone, and the tokens the sim signs in with.

    uv run seed_sim_garden.py owner@aerobloom.local

Creates a garden called "Simulation" owned by that user, with the drone sim's five beds
(sim/src/sim/world.py: tags 20-24, waypoints plant_1..plant_5), a simulated Caretaker in
each and a simulated drone. Writes sim/garden.json for the sim: each Caretaker's and the
drone's token, and the beds' ids, which sim.launch.py puts in the drone's tag roles. Running
it again keeps the garden and its history, and gives the devices new tokens.
Uses DATABASE_URL, so it seeds the hosted project when that's set.
"""

import argparse
import json
import sys
from pathlib import Path

from database import Db, connect, pool
from devices import issue_token
from routers.garden import GRID_COLUMNS

GARDEN_NAME = "Simulation"
# (plant type, plants), one per sim bed, in the sim's order. Bed 5 doesn't water itself, so it
# dries out and shows the dry alert and watering by hand.
BEDS = [("flower", 12), ("tomato", 12), ("lettuce", 12), ("tomato", 14), ("lettuce", 10)]
FIRST_TAG = 20
OUT = Path(__file__).resolve().parents[2] / "sim" / "garden.json"


def main():
    parser = argparse.ArgumentParser(description="Make the simulator's garden and its device tokens.")
    _ = parser.add_argument("email", help="whose garden it is: they sign in to the dashboard with it")
    _ = parser.add_argument("--out", type=Path, default=OUT, help=f"where the sim's tokens go (default {OUT})")
    args = parser.parse_args()
    email: str = args.email
    out: Path = args.out

    with pool, connect() as db:
        user = db.execute("SELECT id FROM auth.users WHERE email = %s", (email,)).fetchone()
        if user is None:
            sys.exit(f"No one has signed up as {email}.")
        garden_id = _garden(db, user["id"])
        beds: dict[str, int] = {}
        caretakers: dict[str, str] = {}
        for number, (plant, plants) in enumerate(BEDS, start=1):
            # The sim's Caretakers call themselves caretaker_bed_<n>; the backend goes by the token
            device_id = f"sim-{garden_id}-bed-{number}"
            issued = issue_token(db, garden_id, device_id, f"Sim Caretaker {number}", "caretaker")
            if issued is None:
                sys.exit(f"{device_id} is paired with another garden.")
            caretakers[f"caretaker_bed_{number}"] = issued.token
            beds[f"plant_{number}"] = _bed(db, garden_id, number, plant, plants, device_id)
        drone = issue_token(db, garden_id, f"sim-{garden_id}-drone", "Sim drone", "drone")
        if drone is None:
            sys.exit("The sim drone is paired with another garden.")
        _ = db.execute(
            "UPDATE devices SET simulated = true WHERE garden_id = %s AND id LIKE %s",
            (garden_id, f"sim-{garden_id}-%"),
        )

    out.parent.mkdir(parents=True, exist_ok=True)
    _ = out.write_text(
        json.dumps({"garden_id": garden_id, "caretakers": caretakers, "drone": drone.token, "beds": beds}, indent=2)
    )
    print(f"Garden {garden_id} ({GARDEN_NAME}) for {email}: beds {', '.join(map(str, beds.values()))}.")
    print(f"The sim's tokens are in {out}; restart the sim to use them.")


def _garden(db: Db, user_id: object) -> int:
    row = db.execute(
        """SELECT g.id FROM gardens g JOIN garden_members m ON m.garden_id = g.id
           WHERE g.name = %s AND m.user_id = %s AND m.role = 'owner' ORDER BY g.id LIMIT 1""",
        (GARDEN_NAME, user_id),
    ).fetchone()
    if row:
        return row["id"]
    created = db.execute(
        "INSERT INTO gardens (name, timezone, created_by) VALUES (%s, 'America/New_York', %s) RETURNING id",
        (GARDEN_NAME, user_id),
    ).fetchone()
    assert created is not None
    return created["id"]


def _bed(db: Db, garden_id: int, number: int, plant: str, plants: int, device_id: str) -> int:
    """The sim bed's id, made or updated to match the sim (found by its tag)."""
    tag = FIRST_TAG + number - 1
    row, col = divmod(number - 1, GRID_COLUMNS)
    found = db.execute(
        "SELECT id FROM beds WHERE garden_id = %s AND marker_id = %s", (garden_id, tag)
    ).fetchone()
    values = (plant, plants, number <= 4, f"plant_{number}", device_id, row, col)
    if found:
        _ = db.execute(
            """UPDATE beds SET plant = %s, plant_count = %s, auto_water = %s, waypoint = %s,
                               device_id = %s, row = %s, col = %s WHERE id = %s""",
            (*values, found["id"]),
        )
        return found["id"]
    created = db.execute(
        """INSERT INTO beds (plant, plant_count, auto_water, waypoint, device_id, row, col,
                             garden_id, marker_id, threshold_pct, water_seconds)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 30, 40) RETURNING id""",
        (*values, garden_id, tag),
    ).fetchone()
    assert created is not None
    return created["id"]


if __name__ == "__main__":
    main()
