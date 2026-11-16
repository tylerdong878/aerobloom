"""The drone camera: a bridge on the ground station streams to the backend, which serves it
to the dashboard as MJPEG.

The bridge is the ROS node aerobloom_bridge/dashboard_bridge in drone/ros2_ws. It runs on
the laptop joined to the Tello's Wi-Fi and opens a WebSocket here, so the backend never
has to reach into the Tello's network. It sends each camera frame as a JPEG in a binary
message, and DroneTelemetry as JSON text about once a second. Nothing is stored except
photos taken for an inspection.
"""

import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, WebSocket
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from routers.inspections import Inspection, inspect_image

router = APIRouter(prefix="/api/drone", tags=["drone"])

BOUNDARY = "frame"
# An inspection photo must be fresher than this, so a stalled stream isn't analysed.
PHOTO_MAX_AGE = timedelta(seconds=2)
NOT_STREAMING = "The drone camera isn't streaming. Is the drone bridge running?"


class DroneTelemetry(BaseModel):
    """Picked from the Tello's state packets by the bridge."""

    battery_pct: int
    height_cm: int  # above the takeoff point; 0 on the ground
    flight_time_s: int  # how long the motors have run


class DroneStatus(BaseModel):
    connected: bool
    connected_at: datetime | None  # changes when the bridge reconnects
    telemetry: DroneTelemetry | None


class DronePhoto(BaseModel):
    bed_id: int


class _Link:
    """What the connected bridge last sent. One bridge at a time."""

    def __init__(self):
        self.connected_at: datetime | None = None
        self.frame: tuple[bytes, datetime] | None = None  # JPEG and when it arrived
        self.telemetry: DroneTelemetry | None = None
        # Notified on every new frame and when the bridge leaves; the MJPEG streams wait on it.
        self.changed: asyncio.Condition = asyncio.Condition()

    async def notify(self):
        async with self.changed:
            self.changed.notify_all()


_link = _Link()


@router.websocket("/ws")
async def bridge_socket(ws: WebSocket):
    """The bridge connects here: JPEG frames as binary messages, telemetry as JSON text."""
    await ws.accept()
    if _link.connected_at is not None:
        await ws.close(1008, "Another drone bridge is already connected")
        return
    _link.connected_at = datetime.now(UTC)
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if (jpeg := message.get("bytes")) is not None:
                _link.frame = (jpeg, datetime.now(UTC))
                await _link.notify()
            elif (text := message.get("text")) is not None:
                _link.telemetry = DroneTelemetry.model_validate_json(text)
    finally:
        _link.connected_at = None
        _link.frame = None
        _link.telemetry = None
        await _link.notify()  # ends the MJPEG streams


@router.get("/status", response_model=DroneStatus)
def status():
    return DroneStatus(
        connected=_link.connected_at is not None,
        connected_at=_link.connected_at,
        telemetry=_link.telemetry,
    )


@router.get("/stream", response_class=StreamingResponse)
async def camera_stream():
    """The live camera as MJPEG, for an <img>. Ends when the bridge disconnects."""
    if _link.frame is None:
        raise HTTPException(503, NOT_STREAMING)
    return StreamingResponse(
        _mjpeg(),
        media_type=f"multipart/x-mixed-replace; boundary={BOUNDARY}",
        headers={"Cache-Control": "no-store"},
    )


async def _mjpeg() -> AsyncGenerator[bytes]:
    # Always the newest frame: a slow viewer skips frames instead of falling behind.
    sent = None
    while True:
        async with _link.changed:
            _ = await _link.changed.wait_for(lambda last=sent: _link.frame is not last)
        sent = _link.frame
        if sent is None:
            return
        jpeg = sent[0]
        yield (
            f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n".encode()
            + jpeg
            + b"\r\n"
        )


# Sync on purpose, like the photo upload: SAM 3 runs in a worker thread.
@router.post("/photo", response_model=Inspection, status_code=201)
def inspect_photo(photo: DronePhoto):
    """Inspect a bed from what the drone camera sees right now."""
    frame = _link.frame
    if frame is None or datetime.now(UTC) - frame[1] > PHOTO_MAX_AGE:
        raise HTTPException(409, NOT_STREAMING)
    jpeg, taken_at = frame
    name = f"drone-{taken_at.astimezone():%Y%m%d-%H%M%S}.jpg"
    return inspect_image(photo.bed_id, jpeg, name, taken_at)
