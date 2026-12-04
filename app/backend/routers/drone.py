"""The drone: its camera streamed to the dashboard, and inspection flights.

A bridge on the ground station (the ROS node aerobloom_bridge/dashboard_bridge in
drone/ros2_ws) runs on the laptop joined to the Tello's Wi-Fi and opens a WebSocket here,
so the backend never has to reach into the Tello's network. It sends each camera frame as
a JPEG in a binary message, and as JSON text DroneTelemetry about once a second and
{"mission": DroneMission} as an inspection flight goes. The backend sends it
{"inspect": {"bed_id"}} to fly to a bed's plants and inspect them, and {"cancel": {}} to
stop. A tour inspects several beds one after another (flights.py flies scheduled ones).
Each inspection is a row in flights; the photos arrive afterwards from the drone's
video_uploader as the bed's inspections.

The bridge signs in with the drone's device token (devices.py), which ties it to one
garden: only that garden's members see the camera, fly it or take photos with it.
"""

import asyncio
import json
import logging
from collections import deque
from collections.abc import AsyncGenerator, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketException,
    status as http_status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from auth import CurrentUser, User, user_from_query
from database import connect
from devices import device_for_token
from routers.activity import record_event
from routers.garden import bed_or_404
from routers.inspections import Inspection, inspect_image

router = APIRouter(prefix="/api/drone", tags=["drone"])
log = logging.getLogger(__name__)

BOUNDARY = "frame"
# An inspection photo must be fresher than this, so a stalled stream isn't analysed.
PHOTO_MAX_AGE = timedelta(seconds=2)
# The frame rate is counted over this much of the recent stream
VIDEO_FPS_WINDOW = timedelta(seconds=3)
# Between a tour's beds, so the last bed's photos can upload first
TOUR_PAUSE_S = 15.0
NOT_STREAMING = "The drone camera isn't streaming. Is the drone bridge running?"
NOT_CONNECTED = "The drone isn't connected. Is the drone bridge running?"
OTHER_GARDEN = "The drone is flying for another garden."


class DroneTelemetry(BaseModel):
    """Picked from the Tello's state packets by the bridge. The optional fields are null
    from a bridge that doesn't send them, such as the simulator's."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

    battery_pct: int
    height_cm: int  # above the takeoff point; 0 on the ground
    flight_time_s: int  # how long the motors have run
    temp_low_c: int | None = None
    temp_high_c: int | None = None  # the Tello won't take off once it runs hot
    tof_cm: int | None = None  # downward distance sensor; reads 10 on the ground
    baro_m: float | None = None
    pitch_deg: int | None = None
    roll_deg: int | None = None
    yaw_deg: int | None = None  # zero where it powered on
    speed_x_ms: float | None = None
    speed_y_ms: float | None = None
    speed_z_ms: float | None = None
    accel_x_g: float | None = None
    accel_y_g: float | None = None
    accel_z_g: float | None = None  # about -1 at rest: gravity
    received_at: datetime | None = None  # set by the backend, so a stalled feed shows


class DroneMission(BaseModel):
    """An inspection flight, as the bridge reports it."""

    # Defaults only fill in what the bridge leaves out; the dashboard always gets every field
    model_config = ConfigDict(json_schema_serialization_defaults_required=True)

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
    tour: str | None  # the tour flying, such as "Scheduled flight 07:30", with beds still to go
    sim: bool  # the drone is the simulator's (seed_sim_garden.py)
    video_fps: float | None  # camera frames the backend got over the last few seconds
    video_age_ms: int | None  # since the newest camera frame arrived


class DronePhoto(BaseModel):
    bed_id: int


class InspectRequest(BaseModel):
    bed_id: int


class Flight(BaseModel):
    """One inspection flight to a bed, from the flights table."""

    id: int
    bed_id: int | None
    trigger: Literal["manual", "schedule", "threshold"]
    status: Literal["requested", "flying", "completed", "aborted", "failed"]
    requested_at: datetime
    took_off_at: datetime | None
    landed_at: datetime | None
    battery_start_pct: int | None
    battery_end_pct: int | None
    error: str | None
    schedule_id: int | None


class _Link:
    """What the connected bridge last sent, and the flight it's on. One bridge at a time."""

    def __init__(self):
        self.connected_at: datetime | None = None
        self.garden_id: int | None = None  # the drone's garden, while the bridge is connected
        self.device_id: str | None = None  # the bridge's device, while it's connected
        self.simulated: bool = False
        self.ws: WebSocket | None = None
        self.frame: tuple[bytes, datetime] | None = None  # JPEG and when it arrived
        self.frame_times: deque[datetime] = deque(maxlen=200)  # for the frame rate
        self.telemetry: DroneTelemetry | None = None
        self.mission: DroneMission | None = None
        self.flight_id: int | None = None  # the flights row of the mission
        self.took_off: bool = False
        self.cancelled: bool = False
        # A tour: the beds still to inspect after the current one, and what it's called
        self.tour: list[int] = []
        self.tour_name: str = ""
        self.tour_schedule: int | None = None
        # Notified on every new frame and when the bridge leaves; the MJPEG streams wait on it.
        self.changed: asyncio.Condition = asyncio.Condition()

    async def notify(self):
        async with self.changed:
            self.changed.notify_all()


_link = _Link()


def _sees_drone(user: User, garden_id: int) -> bool:
    """Whether the bridge is connected for this garden, and the user is in it."""
    if _link.garden_id is None or _link.garden_id != garden_id:
        return False
    with connect(user) as db:
        row = db.execute("SELECT is_garden_member(%s) AS member", (garden_id,)).fetchone()
    return row is not None and row["member"]


async def _in_thread[T](work: Callable[[], T]) -> T:
    # Database calls from the WebSocket and the scheduler, off the event loop
    return await run_in_threadpool(work)


async def _quietly(work: Callable[[], None]):
    """For recording a flight as it goes: a database error is logged, and the drone's
    connection (and the flight) carries on."""
    try:
        await run_in_threadpool(work)
    except Exception:
        log.exception("Recording the drone's flight")


@router.websocket("/ws")
async def bridge_socket(ws: WebSocket):
    """The bridge connects here: JPEG frames as binary messages, telemetry and mission
    updates as JSON text. It sends the drone's device token as Authorization: Bearer <token>."""
    scheme, _, token = (ws.headers.get("authorization") or "").partition(" ")
    try:
        device = await run_in_threadpool(
            device_for_token, token if scheme.lower() == "bearer" else None, "drone"
        )
    except HTTPException as error:
        # Refuses the handshake, so the bridge sees a 403 and says why it can't connect
        raise WebSocketException(http_status.WS_1008_POLICY_VIOLATION, error.detail) from error
    await ws.accept()
    if _link.connected_at is not None:
        await ws.close(1008, "Another drone bridge is already connected")
        return
    _link.connected_at = datetime.now(UTC)
    _link.garden_id = device.garden_id
    _link.device_id = device.id
    _link.simulated = device.simulated
    _link.ws = ws
    _link.mission = None
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if (jpeg := message.get("bytes")) is not None:
                arrived = datetime.now(UTC)
                _link.frame = (jpeg, arrived)
                _link.frame_times.append(arrived)
                await _link.notify()
            elif (text := message.get("text")) is not None:
                data: dict[str, object] = json.loads(text)
                if "mission" in data:
                    await _on_mission(DroneMission.model_validate(data["mission"]))
                else:
                    _link.telemetry = DroneTelemetry.model_validate(
                        {**data, "received_at": datetime.now(UTC)}
                    )
    finally:
        # Recording the end can fail (the database); the link is freed for the next bridge
        # either way, or the backend would refuse every bridge after this one.
        _link.ws = None
        try:
            await _end_tour("the drone bridge disconnected")
            mission = _link.mission
            if mission is not None and mission.active:
                ended = mission.model_copy(
                    update={"active": False, "success": False, "error": "The drone bridge disconnected"}
                )
                await _on_mission(ended)
        except Exception:
            log.exception("Recording the end of the drone's flight")
        finally:
            _link.tour, _link.tour_name, _link.tour_schedule = [], "", None
            _link.flight_id = None
            _link.connected_at = None
            _link.garden_id = None
            _link.device_id = None
            _link.frame = None
            _link.frame_times.clear()
            _link.telemetry = None
            await _link.notify()  # ends the MJPEG streams


async def disconnect(device_id: str):
    """Drop the bridge if it's this device, for when its token stops working: a token is
    only checked as the bridge connects. It retries, and is refused without a working one."""
    ws = _link.ws
    if ws is None or _link.device_id != device_id:
        return
    # Let go of it first: the drone counts as gone from now on, and a closing socket
    # refuses anything sent to it, a second close included
    _link.ws, _link.device_id = None, None
    try:
        await ws.close(1008, "The drone's token was revoked or replaced")
    except RuntimeError:
        pass  # it was already closing


def _battery() -> int | None:
    return _link.telemetry.battery_pct if _link.telemetry else None


async def _on_mission(mission: DroneMission):
    was = _link.mission
    _link.mission = mission
    garden_id, flight_id = _link.garden_id, _link.flight_id
    # Off the ground: the first step past REQUESTED and STARTING
    if mission.active and not _link.took_off and mission.state not in ("REQUESTED", "STARTING"):
        _link.took_off = True
        if flight_id is not None:
            battery = _battery()
            await _quietly(lambda: _update_flight(flight_id, "flying", took_off=True, battery=battery))
    if was is None or not was.active or mission.active:
        return

    # The bed's inspection has ended
    status = "completed" if mission.success else "aborted" if _link.cancelled else "failed"
    name = _link.tour_name or "Inspection flight"
    result = "Done" if mission.success else "Cancelled" if _link.cancelled else f"Failed: {mission.error or 'unknown'}"
    battery = _battery()

    def record():
        if flight_id is not None:
            _update_flight(flight_id, status, landed=True, battery=battery, error=None if mission.success else mission.error)
        if garden_id is not None:
            with connect() as db:
                record_event(db, garden_id, "flight", name, result, mission.bed_id)

    await _quietly(record)
    _link.flight_id, _link.took_off, _link.cancelled = None, False, False
    if _link.tour:
        _ = asyncio.get_running_loop().create_task(_next_in_tour())
    else:
        _link.tour_name, _link.tour_schedule = "", None


def _update_flight(
    flight_id: int,
    status: str,
    *,
    took_off: bool = False,
    landed: bool = False,
    battery: int | None = None,
    error: str | None = None,
):
    with connect() as db:
        _ = db.execute(
            """UPDATE flights SET status = %(status)s::flight_status,
                   took_off_at = CASE WHEN %(took_off)s THEN now() ELSE took_off_at END,
                   battery_start_pct = CASE WHEN %(took_off)s THEN %(battery)s ELSE battery_start_pct END,
                   landed_at = CASE WHEN %(landed)s THEN now() ELSE landed_at END,
                   battery_end_pct = CASE WHEN %(landed)s THEN %(battery)s ELSE battery_end_pct END,
                   reached_target_at = CASE WHEN %(status)s::flight_status = 'completed' THEN coalesce(reached_target_at, now()) ELSE reached_target_at END,
                   error = coalesce(%(error)s, error)
               WHERE id = %(id)s""",
            {"id": flight_id, "status": status, "took_off": took_off, "landed": landed, "battery": battery, "error": error},
        )


async def _next_in_tour():
    await asyncio.sleep(TOUR_PAUSE_S)
    garden_id = _link.garden_id
    while _link.tour and garden_id is not None:
        bed_id = _link.tour.pop(0)
        try:
            _ = await start_inspection(garden_id, bed_id, "schedule", None, _link.tour_schedule)
            return
        except HTTPException as error:
            name = _link.tour_name
            await _in_thread(lambda: _event(garden_id, name, f"Skipped: {error.detail}", bed_id))
    _link.tour_name, _link.tour_schedule = "", None


async def _end_tour(why: str):
    """Drop the tour's remaining beds. Its name stays for the mission still flying, if any,
    and is cleared when that one ends."""
    garden_id, name, beds = _link.garden_id, _link.tour_name, _link.tour
    if beds and garden_id is not None:
        rest = ", ".join(map(str, beds))
        await _in_thread(lambda: _event(garden_id, name, f"Stopped, {why}: beds {rest} not inspected"))
    _link.tour = []
    if _link.mission is None or not _link.mission.active:
        _link.tour_name, _link.tour_schedule = "", None


def _event(garden_id: int, detail: str, result: str, bed_id: int | None = None):
    with connect() as db:
        record_event(db, garden_id, "flight", detail, result, bed_id)


def flying(garden_id: int) -> str | None:
    """Why the garden's drone can't start a flight now, or None if it can."""
    if _link.ws is None:
        return NOT_CONNECTED
    if _link.garden_id != garden_id:
        return OTHER_GARDEN
    if _link.mission is not None and _link.mission.active or _link.tour:
        return "The drone is already flying an inspection"
    return None


async def start_tour(garden_id: int, bed_ids: list[int], name: str, schedule_id: int):
    """Inspect the beds one after another. Raises HTTPException if the first can't start."""
    _link.tour, _link.tour_name, _link.tour_schedule = list(bed_ids[1:]), name, schedule_id
    try:
        _ = await start_inspection(garden_id, bed_ids[0], "schedule", None, schedule_id)
    except HTTPException:
        _link.tour, _link.tour_name, _link.tour_schedule = [], "", None
        raise


async def start_inspection(
    garden_id: int,
    bed_id: int,
    trigger: Literal["manual", "schedule"],
    requested_by: UUID | None,
    schedule_id: int | None = None,
) -> DroneMission:
    """Send the drone to inspect one of its garden's beds, recorded as a flight."""
    if _link.ws is None:
        raise HTTPException(409, NOT_CONNECTED)
    if _link.garden_id != garden_id:
        raise HTTPException(409, OTHER_GARDEN)
    if _link.mission is not None and _link.mission.active:
        raise HTTPException(409, f"The drone is already inspecting bed {_link.mission.bed_id}")

    def record() -> int:
        with connect() as db:
            bed = db.execute("SELECT garden_id FROM beds WHERE id = %s", (bed_id,)).fetchone()
            if bed is None or bed["garden_id"] != garden_id:
                raise HTTPException(404, f"Bed {bed_id} not found")
            row = db.execute(
                """INSERT INTO flights (garden_id, bed_id, trigger, requested_by, schedule_id)
                   VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                (garden_id, bed_id, trigger, requested_by, schedule_id),
            ).fetchone()
        assert row is not None
        return row["id"]

    _link.flight_id = await _in_thread(record)
    _link.took_off, _link.cancelled = False, False
    _link.mission = DroneMission(bed_id=bed_id, state="REQUESTED", active=True)
    await _link.ws.send_text(json.dumps({"inspect": {"bed_id": bed_id}}))
    return _link.mission


GardenId = Annotated[int, Query(description="The garden the dashboard is showing")]


@router.get("/status", response_model=DroneStatus)
def status(user: CurrentUser, garden_id: GardenId):
    """Whether this garden's drone is streaming. Another garden's drone counts as not connected."""
    if not _sees_drone(user, garden_id):
        return DroneStatus(
            connected=False,
            connected_at=None,
            telemetry=None,
            mission=None,
            tour=None,
            sim=False,
            video_fps=None,
            video_age_ms=None,
        )
    now = datetime.now(UTC)
    recent = [at for at in _link.frame_times if now - at <= VIDEO_FPS_WINDOW]
    return DroneStatus(
        connected=True,
        connected_at=_link.connected_at,
        telemetry=_link.telemetry,
        mission=_link.mission,
        tour=_link.tour_name or None,
        sim=_link.simulated,
        video_fps=round(len(recent) / VIDEO_FPS_WINDOW.total_seconds(), 1),
        video_age_ms=None if _link.frame is None else int((now - _link.frame[1]).total_seconds() * 1000),
    )


@router.post("/inspect", response_model=DroneMission, status_code=202)
async def inspect_bed(request: InspectRequest, user: CurrentUser):
    """Fly the drone to the bed's plants and inspect them. Returns at once; follow `mission`
    in the status. The photos show up as the bed's inspections after landing."""

    def bed_garden() -> int:
        with connect(user) as db:
            return bed_or_404(db, request.bed_id).garden_id

    garden_id = await _in_thread(bed_garden)
    if _link.tour:
        raise HTTPException(409, f"The drone is on {_link.tour_name.lower()}")
    return await start_inspection(garden_id, request.bed_id, "manual", user.id)


@router.post("/cancel", response_model=DroneMission)
async def cancel_inspection(user: CurrentUser, garden_id: GardenId):
    """Stop the inspection flight, and any tour it's on. The drone hovers where it is."""
    if not await _in_thread(lambda: _sees_drone(user, garden_id)):
        raise HTTPException(409, NOT_CONNECTED)
    mission = _link.mission
    if mission is not None and _link.tour:  # between a tour's beds
        await _end_tour("cancelled")
        if not mission.active:
            return mission
    if mission is None or not mission.active or _link.ws is None:
        raise HTTPException(409, "No inspection flight to cancel")
    _link.cancelled = True
    await _link.ws.send_text(json.dumps({"cancel": {}}))
    return mission


@router.get("/flights", response_model=list[Flight])
def list_flights(user: CurrentUser, garden_id: GardenId, limit: int = Query(30, ge=1, le=200)):
    """The garden's inspection flights, newest first."""
    with connect(user) as db:
        rows = db.execute(
            "SELECT * FROM flights WHERE garden_id = %s ORDER BY requested_at DESC LIMIT %s",
            (garden_id, limit),
        ).fetchall()
    return [Flight.model_validate(row) for row in rows]


@router.get("/stream", response_class=StreamingResponse)
def camera_stream(user: Annotated[User, Depends(user_from_query)], garden_id: GardenId):
    """The garden's live drone camera as MJPEG, for an <img>. Ends when the bridge disconnects.
    The sign-in comes as ?access_token=, since an <img> can't send headers."""
    if _link.frame is None or not _sees_drone(user, garden_id):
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
def inspect_photo(photo: DronePhoto, user: CurrentUser):
    """Inspect a bed from what the drone camera sees right now."""
    frame = _link.frame
    if frame is None or datetime.now(UTC) - frame[1] > PHOTO_MAX_AGE:
        raise HTTPException(409, NOT_STREAMING)
    with connect(user) as db:
        garden_id = bed_or_404(db, photo.bed_id).garden_id
    if garden_id != _link.garden_id:
        raise HTTPException(409, OTHER_GARDEN)
    jpeg, taken_at = frame
    name = f"drone-{taken_at.astimezone():%Y%m%d-%H%M%S}.jpg"
    return inspect_image(user, photo.bed_id, jpeg, name, taken_at)
