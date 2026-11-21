"""Pair a device with a garden and print its new token, straight against the database.

    uv run issue_device_token.py 1 caretaker-1                     # the ESP32
    uv run issue_device_token.py 1 ground-station --kind drone     # the drone's laptop

The same as POST /api/gardens/{id}/devices on the dashboard API, for whoever runs the
backend. Running it again for a device gives it a new token; the old one stops working.
Uses DATABASE_URL, so it pairs on the hosted project when that's set.
"""

import argparse
import sys
from typing import get_args

from database import connect, pool
from devices import DeviceKind, issue_token


def main():
    parser = argparse.ArgumentParser(
        description="Pair a device with a garden and print its new token."
    )
    _ = parser.add_argument("garden_id", type=int)
    _ = parser.add_argument("device_id", help="a name of your choosing, such as caretaker-1")
    _ = parser.add_argument("--kind", choices=get_args(DeviceKind), default="caretaker")
    _ = parser.add_argument("--name", help="what the dashboard calls it")
    args = parser.parse_args()
    garden_id: int = args.garden_id
    device_id: str = args.device_id
    kind: DeviceKind = args.kind
    name: str | None = args.name

    with pool:
        with connect() as db:
            garden = db.execute(
                "SELECT name FROM gardens WHERE id = %s", (garden_id,)
            ).fetchone()
            if garden is None:
                sys.exit(f"There's no garden {garden_id}.")
            issued = issue_token(db, garden_id, device_id, name, kind)
    if issued is None:
        sys.exit(f"{device_id} is paired with another garden.")
    print(f"Paired {issued.kind} {issued.id} with {garden['name']}. Its token:")
    print(issued.token)


if __name__ == "__main__":
    main()
