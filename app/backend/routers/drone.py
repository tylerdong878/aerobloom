"""Missions and the live channel. Drone parts wait on the ROS 2 bridge (drone/ros2_ws aerobloom_bridge)."""

import asyncio
from typing import Literal

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from database import connect

router = APIRouter(tags=["drone"])

NODE_POLL_SECONDS = 2


class MissionCommand(BaseModel):
    command: Literal["pause", "resume", "return_home", "land"]


class MissionRequest(BaseModel):
    bed_ids: list[int] | None = None


@router.get("/api/missions/current")
def current_mission() -> None:
    """The running mission, or null. Always null until the drone bridge reports missions."""


@router.post("/api/missions", status_code=202)
def start_mission(_: MissionRequest):
    raise HTTPException(
        503,
        "The drone bridge isn't running yet, so missions can't start from the dashboard.",
    )


@router.post("/api/missions/{mission_id}/command")
def mission_command(mission_id: int, _: MissionCommand):
    raise HTTPException(404, f"Mission {mission_id} isn't running.")


def _node_message(last_id: int) -> tuple[int, dict[str, object] | None]:
    with connect() as db:
        row = db.execute(
            """SELECT id, device_id, received_at,
                      json_extract(reading, '$.air_temperature_c') AS temp_c,
                      json_extract(reading, '$.air_humidity_percent') AS humidity_pct,
                      json_extract(reading, '$.air_pressure_hpa') AS pressure_hpa
               FROM readings ORDER BY id DESC LIMIT 1"""
        ).fetchone()
    if row is None or row["id"] == last_id:
        return last_id, None
    return row["id"], {
        "type": "node",
        "data": {
            "device_id": row["device_id"],
            "heartbeat_at": row["received_at"],
            # The Caretaker has no pump, reservoir or battery sensing yet.
            "pump": None,
            "pump_bed_id": None,
            "reservoir_pct": None,
            "battery_v": None,
            "temp_c": row["temp_c"],
            "humidity_pct": row["humidity_pct"],
            "pressure_hpa": row["pressure_hpa"],
        },
    }


@router.websocket("/ws")
async def live(socket: WebSocket):
    """Pushes each new Caretaker reading as a `node` message. Drone telemetry joins once the bridge exists."""
    await socket.accept()
    last_id = 0
    try:
        while True:
            last_id, message = await asyncio.to_thread(_node_message, last_id)
            if message:
                await socket.send_json(message)
            await asyncio.sleep(NODE_POLL_SECONDS)
    except WebSocketDisconnect:
        pass
