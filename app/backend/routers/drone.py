"""The drone camera: a bridge on the ground station streams to the backend, which serves it
to the dashboard as MJPEG.

The bridge is the ROS node aerobloom_bridge/dashboard_bridge in drone/ros2_ws. It runs on
the laptop joined to the Tello's Wi-Fi and opens a WebSocket here, so the backend never
has to reach into the Tello's network. It sends each camera frame as a JPEG in a binary
message, and DroneTelemetry as JSON text about once a second. Nothing is stored except
photos taken for an inspection.

The same socket carries inspection flights: the backend sends {"inspect": {"bed_id"}} or
{"cancel": {}}, and the bridge runs the drone's inspector on the bed's plants and answers
with {"mission": DroneMission} as it goes. The photos arrive afterwards like any other
inspection, uploaded by the drone's video_uploader.
"""

import asyncio
import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, WebSocket
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from database import SIM, connect
from routers.activity import record_event
from routers.garden import bed_or_404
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


class DroneMission(BaseModel):
    """An inspection flight, as the bridge reports it."""

    bed_id: int
    plant_id: str | None = None  # the plant being inspected now
    state: str  # the inspector's state, e.g. NAVIGATE, PATTERN, LAND; REQUESTED until it starts
    progress: float = 0.0  # 0..1 over this plant
    active: bool  # false once it has finished, failed or been cancelled
    success: bool | None = None
    error: str | None = None


class DroneStatus(BaseModel):
    connected: bool
    connected_at: datetime | None  # changes when the bridge reconnects
    telemetry: DroneTelemetry | None
    mission: DroneMission | None  # the current or last inspection flight
    sim: bool  # the backend runs on the drone simulator's garden (AEROBLOOM_SIM=1)


class DronePhoto(BaseModel):
    bed_id: int


class InspectRequest(BaseModel):
    bed_id: int


class _Link:
    """What the connected bridge last sent. One bridge at a time."""

    def __init__(self):
        self.connected_at: datetime | None = None
        self.frame: tuple[bytes, datetime] | None = None  # JPEG and when it arrived
        self.telemetry: DroneTelemetry | None = None
        self.mission: DroneMission | None = None
        self.ws: WebSocket | None = None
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
    _link.ws = ws
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if (jpeg := message.get("bytes")) is not None:
                _link.frame = (jpeg, datetime.now(UTC))
                await _link.notify()
            elif (text := message.get("text")) is not None:
                data: dict[str, object] = json.loads(text)
                if "mission" in data:
                    _on_mission(DroneMission.model_validate(data["mission"]))
                else:
                    _link.telemetry = DroneTelemetry.model_validate(data)
    finally:
        _link.ws = None
        if _link.mission is not None and _link.mission.active:
            _link.mission = _link.mission.model_copy(
                update={
                    "active": False,
                    "success": False,
                    "error": "The drone bridge disconnected",
                }
            )
        _link.connected_at = None
        _link.frame = None
        _link.telemetry = None
        await _link.notify()  # ends the MJPEG streams


def _on_mission(mission: DroneMission):
    was = _link.mission
    _link.mission = mission
    if was is not None and was.active and not mission.active:
        with connect() as db:
            record_event(
                db,
                "flight",
                "Inspection flight",
                "Done" if mission.success else f"Failed: {mission.error or 'unknown'}",
                mission.bed_id,
            )


@router.get("/status", response_model=DroneStatus)
def status():
    return DroneStatus(
        connected=_link.connected_at is not None,
        connected_at=_link.connected_at,
        telemetry=_link.telemetry,
        mission=_link.mission,
        sim=SIM,
    )


@router.post("/inspect", response_model=DroneMission, status_code=202)
async def inspect_bed(request: InspectRequest):
    """Fly the drone to the bed's plants and inspect them. Returns at once; follow
    `mission` in the status. The photos show up as the bed's inspections after landing."""
    with connect() as db:
        _ = bed_or_404(db, request.bed_id)
    if _link.ws is None:
        raise HTTPException(
            409, "The drone isn't connected. Is the drone bridge running?"
        )
    if _link.mission is not None and _link.mission.active:
        raise HTTPException(
            409, f"The drone is already inspecting bed {_link.mission.bed_id}"
        )
    _link.mission = DroneMission(bed_id=request.bed_id, state="REQUESTED", active=True)
    await _link.ws.send_text(json.dumps({"inspect": {"bed_id": request.bed_id}}))
    return _link.mission


@router.post("/cancel", response_model=DroneMission)
async def cancel_inspection():
    """Stop the inspection flight. The drone hovers where it is, for teleop."""
    mission = _link.mission
    if mission is None or not mission.active or _link.ws is None:
        raise HTTPException(409, "No inspection flight to cancel")
    await _link.ws.send_text(json.dumps({"cancel": {}}))
    return mission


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
