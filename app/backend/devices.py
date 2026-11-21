"""Machines that call the backend: the Caretaker ESP32 and the drone's ground station.

Each device has a token of its own, made when a garden's owner pairs it and sent as
`Authorization: Bearer <token>`. Only its SHA-256 hash is stored, in devices.token_hash.
A device acts for the one garden it's paired with. Its requests run as the backend, past
row-level security, so every device route has to keep to device.garden_id itself.
"""

import hashlib
import secrets
from typing import Annotated, Literal

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from database import Db, connect

DeviceKind = Literal["caretaker", "drone"]

# Marks a device token, so it can't be mistaken for a sign-in and secret scanners spot it
TOKEN_PREFIX = "abd_"

_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="DeviceToken",
    description="A device's token, from pairing it with a garden",
)


class Device(BaseModel):
    """A device, as the garden's members see it."""

    id: str
    name: str | None
    kind: DeviceKind


class IssuedDevice(Device):
    token: str  # shown only this once; the backend keeps just its hash


class CallingDevice(BaseModel):
    id: str
    garden_id: int
    kind: DeviceKind
    simulated: bool = False  # made by seed_sim_garden.py for the simulator


def hash_token(token: str) -> str:
    # A plain hash is enough: the token is random, so there's nothing to guess.
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(
    db: Db, garden_id: int, device_id: str, name: str | None, kind: DeviceKind
) -> IssuedDevice | None:
    """Pair the device with the garden under a new token, which replaces any old one.
    None if the device is paired with another garden. db must run as the backend."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = db.execute(
        """INSERT INTO devices (id, garden_id, name, kind, token_hash) VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (id) DO UPDATE
               SET garden_id = excluded.garden_id, name = coalesce(excluded.name, devices.name),
                   kind = excluded.kind, token_hash = excluded.token_hash
               WHERE devices.garden_id IS NULL OR devices.garden_id = excluded.garden_id
           RETURNING id, name, kind""",
        (device_id, garden_id, name, kind, hash_token(token)),
    ).fetchone()
    return None if row is None else IssuedDevice(**row, token=token)


def device_for_token(token: str | None, kind: DeviceKind) -> CallingDevice:
    if not token:
        raise HTTPException(401, "Send the device's token as Authorization: Bearer <token>.")
    if not token.startswith(TOKEN_PREFIX):
        raise HTTPException(401, f"Only a paired device can call this, with its {TOKEN_PREFIX}… token.")
    with connect() as db:
        row = db.execute(
            """UPDATE devices SET last_seen_at = now()
               WHERE token_hash = %s AND garden_id IS NOT NULL
               RETURNING id, garden_id, kind, simulated""",
            (hash_token(token),),
        ).fetchone()
    if row is None:
        raise HTTPException(
            401, "Unknown device token. Pair the device again to get a new one."
        )
    device = CallingDevice.model_validate(row)
    if device.kind != kind:
        raise HTTPException(403, f"{device.id} is a {device.kind}, not a {kind}.")
    return device


def _token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str | None:
    return credentials.credentials if credentials else None


def _caretaker(token: Annotated[str | None, Depends(_token)]) -> CallingDevice:
    return device_for_token(token, "caretaker")


def _drone(token: Annotated[str | None, Depends(_token)]) -> CallingDevice:
    return device_for_token(token, "drone")


Caretaker = Annotated[CallingDevice, Depends(_caretaker)]
Drone = Annotated[CallingDevice, Depends(_drone)]
