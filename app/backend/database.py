"""The Postgres database shared by every router.

The schema lives in app/supabase/migrations. Set DATABASE_URL to use the hosted project.
"""

import json
from collections.abc import Generator
from contextlib import contextmanager

from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from auth import User
from config import DATABASE_URL

# Opened and closed by the lifespan in main.py
pool = ConnectionPool[Connection[DictRow]](
    DATABASE_URL,
    connection_class=Connection[DictRow],
    kwargs={"row_factory": dict_row},
    # Each request holds one only for its queries (no storage calls inside a transaction).
    # Room for a few open dashboards polling, the Caretaker and the drone, and well under
    # what Supabase allows a project.
    min_size=2,
    max_size=10,
    open=False,
)

Db = Connection[DictRow]


@contextmanager
def connect(user: User | None = None) -> Generator[Db]:
    """A transaction that commits on success and rolls back on error.

    With a user, it runs as them: row-level security limits it to their gardens, the same
    as the Supabase API would. Without one it runs as the backend and sees everything,
    which is only for the ESP32 and the drone bridge, and for checks already made as a user.
    """
    with pool.connection() as db:
        if user is not None:
            _ = db.execute(
                "SELECT set_config('role', 'authenticated', true), set_config('request.jwt.claims', %s, true)",
                (json.dumps(user.claims),),
            )
        yield db


def garden_or_404(db: Db, garden_id: int) -> DictRow:
    """The garden, if the user is in it."""
    row = db.execute("SELECT * FROM gardens WHERE id = %s", (garden_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"Garden {garden_id} not found")
    return row


def require_owner(db: Db, garden_id: int, action: str):
    _ = garden_or_404(db, garden_id)
    row = db.execute("SELECT is_garden_owner(%s) AS owner", (garden_id,)).fetchone()
    if row is None or not row["owner"]:
        raise HTTPException(403, f"Only the garden's owner can {action}.")
