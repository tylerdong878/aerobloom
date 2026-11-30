"""Inspection photos: find the plants with SAM 3, measure them, and keep the photo.

Photos come only from the drone: the photos its ground station uploads after an inspection
flight, or the live camera's current frame (see drone.py).
The photo goes to Supabase Storage as a media row; the inspection holds the plants SAM 3
found and what the bed's plant type's analyses measured (see aerobloom_processing.plants).
"""

import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import cv2
from aerobloom_processing import (
    CHECKPOINT,
    AnalysisResult,
    Frame,
    FrameResult,
    PlantType,
    analyse_frame,
    decode_image,
    load_model,
    plant_type,
)
from fastapi import APIRouter, Form, HTTPException, Query, Response, UploadFile
from huggingface_hub import get_token
from psycopg.types.json import Jsonb
from pydantic import BaseModel

import storage
from auth import CurrentUser, User
from config import DEMO_PROPS
from database import Db, connect
from devices import CallingDevice, Drone
from routers.activity import record_event
from routers.garden import Bed, bed_or_404

router = APIRouter(prefix="/api", tags=["inspections"])

MAX_SIDE_PX = (
    1600  # bigger photos are shrunk first; SAM 3 works at about 1000 px anyway
)
JPEG_QUALITY = 88
SETUP_HINT = (
    "SAM 3 isn't set up on the backend yet. Accept the licence at "
    "huggingface.co/facebook/sam3, run `uv run hf auth login` in app/backend, then try again."
)

# One analysis at a time, so uploads queue for the GPU instead of fighting over it.
_analysis_lock = threading.Lock()


class InspectedPlant(BaseModel):
    outline: list[list[tuple[int, int]]]  # polygons in image pixels
    confidence: float


class Inspection(BaseModel):
    id: int
    bed_id: int
    flight_id: int | None
    ts: datetime
    image_url: str | None  # signed, so it works in an <img> for about an hour
    source: str | None  # the photo's original file name
    width: int | None  # image size in pixels, the space plant outlines are in
    height: int | None
    plant_count: int | None
    plants: list[InspectedPlant]
    scale_mm_per_px: float | None  # from the AprilTag; None when it wasn't in view
    # What the bed's plant type's analyses measured, by analysis key
    analyses: dict[str, AnalysisResult]


_SELECT = """SELECT i.*, m.storage_path, m.uploaded_at, m.source, m.width, m.height
             FROM inspections i JOIN media m ON m.id = i.media_id"""


def _inspections(rows: list[dict[str, Any]]) -> list[Inspection]:
    urls = storage.signed_urls([r["storage_path"] for r in rows if r["uploaded_at"]])
    return [
        Inspection.model_validate({**row, "image_url": urls.get(row["storage_path"])})
        for row in rows
    ]


@router.get("/beds/{bed_id}/inspections", response_model=list[Inspection])
def bed_inspections(
    bed_id: int,
    user: CurrentUser,
    days: int | None = Query(None, ge=1, le=365),
    limit: int = Query(8, ge=1, le=500),
):
    """With days: everything in that window, oldest first (for charts). Otherwise the latest few."""
    with connect(user) as db:
        _ = bed_or_404(db, bed_id)
        if days:
            since = datetime.now(UTC) - timedelta(days=days)
            rows = db.execute(
                f"{_SELECT} WHERE i.bed_id = %s AND i.ts >= %s ORDER BY i.ts",
                (bed_id, since),
            ).fetchall()
        else:
            rows = db.execute(
                f"{_SELECT} WHERE i.bed_id = %s ORDER BY i.ts DESC LIMIT %s",
                (bed_id, limit),
            ).fetchall()
    return _inspections(rows)


# Sync on purpose: FastAPI runs it in a worker thread, so analysis doesn't block the server.
@router.post("/beds/{bed_id}/inspections", response_model=Inspection, status_code=201)
def inspect_photo(
    bed_id: int,
    image: UploadFile,
    drone: Drone,
    taken_at: Annotated[
        datetime | None,
        Form(description="When the photo was taken. Defaults to now."),
    ] = None,
):
    """Find the plants in a photo of this bed, measure them, and save it all.

    The drone's ground station calls this with its device token, after a flight.
    Well under a second on a GPU, tens of seconds on a CPU, and the first photo after a
    restart also waits for the model to load. A photo with no plants in it isn't saved.
    """
    return inspect_image(
        drone, bed_id, image.file.read(), image.filename or "photo.jpg", taken_at
    )


def inspect_image(
    caller: User | CallingDevice,
    bed_id: int,
    data: bytes,
    name: str,
    taken_at: datetime | None = None,
) -> Inspection:
    """Analyse a drone photo of the bed and save it as an inspection: from the ground
    station after a flight, or the live camera's frame when a user asks for one."""
    with _connect(caller) as db:
        bed = _callers_bed(db, caller, bed_id)
    try:
        frame = _shrink(decode_image(data, source=name))
    except ValueError as error:
        raise HTTPException(
            400, f"{name} isn't an image the backend can read."
        ) from error

    result = _analyse(frame, plant_type(bed.plant))
    if not result.plants and not (DEMO_PROPS and _found_fruit(result)):
        raise HTTPException(
            422, f"No plants found in {name}. Try a closer, brighter photo of the bed."
        )

    # Save the frame as analysed, so the outlines line up with it whatever the original was.
    ok, jpeg = cv2.imencode(
        ".jpg", frame.image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
    )
    if not ok:
        raise HTTPException(500, "Couldn't save the photo.")
    photo = jpeg.tobytes()
    path = f"{bed.garden_id}/beds/{bed_id}/{uuid.uuid4().hex}.jpg"
    storage.upload(path, photo, "image/jpeg")

    plants = [
        InspectedPlant(
            outline=plant.outline,
            confidence=round(plant.confidence, 3),
        ).model_dump()
        for plant in result.plants
    ]
    count = len(plants)
    ts = taken_at or datetime.now(UTC)
    try:
        with _connect(caller) as db:
            # The bed may have been deleted during the analysis
            _ = _callers_bed(db, caller, bed_id)
            flight_id = _flight_of(db, bed_id, ts)
            media = db.execute(
                """INSERT INTO media (garden_id, kind, flight_id, bed_id, storage_path, content_type, bytes,
                                      width, height, source, captured_at, uploaded_at)
                   VALUES (%s, 'bed_photo', %s, %s, %s, 'image/jpeg', %s, %s, %s, %s, %s, now())
                   RETURNING id""",
                (
                    bed.garden_id,
                    flight_id,
                    bed_id,
                    path,
                    len(photo),
                    result.width,
                    result.height,
                    name,
                    ts,
                ),
            ).fetchone()
            assert media is not None
            analyses = {key: a.model_dump() for key, a in result.analyses.items()}
            inspection = db.execute(
                """INSERT INTO inspections (garden_id, bed_id, flight_id, media_id, ts, model, model_version,
                                            plant_count, plants, scale_mm_per_px, analyses)
                   VALUES (%s, %s, %s, %s, %s, 'sam3', %s, %s, %s, %s, %s) RETURNING id""",
                (
                    bed.garden_id,
                    bed_id,
                    flight_id,
                    media["id"],
                    ts,
                    CHECKPOINT,
                    count,
                    Jsonb(plants),
                    result.scale_mm_per_px,
                    Jsonb(analyses),
                ),
            ).fetchone()
            assert inspection is not None
            record_event(
                db,
                bed.garden_id,
                "inspect",
                f"Photo {name}, {count} {'plant' if count == 1 else 'plants'}",
                "Inspected",
                bed_id,
            )
            row = db.execute(
                f"{_SELECT} WHERE i.id = %s", (inspection["id"],)
            ).fetchone()
    except BaseException:
        storage.remove([path])
        raise
    assert row is not None
    return _inspections([row])[0]


@router.delete("/inspections/{inspection_id}", status_code=204, response_class=Response)
def delete_inspection(inspection_id: int, user: CurrentUser):
    """Removes the inspection and its photo, such as a blurry shot. History events stay."""
    with connect(user) as db:
        row = db.execute(
            "SELECT media_id FROM inspections WHERE id = %s", (inspection_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, f"Inspection {inspection_id} not found")
        # The inspection goes with its photo
        photo = db.execute(
            "DELETE FROM media WHERE id = %s RETURNING storage_path", (row["media_id"],)
        ).fetchone()
    if photo is not None:
        storage.remove([photo["storage_path"]])
    return Response(status_code=204)


def _flight_of(db: Db, bed_id: int, taken_at: datetime) -> int | None:
    """The inspection flight to the bed that the photo was taken on, if there was one."""
    row = db.execute(
        """SELECT id FROM flights WHERE bed_id = %s AND requested_at <= %s
             AND coalesce(landed_at, now()) >= %s - interval '5 minutes'
           ORDER BY requested_at DESC LIMIT 1""",
        (bed_id, taken_at, taken_at),
    ).fetchone()
    return row["id"] if row else None


def _connect(caller: User | CallingDevice):
    # A device runs as the backend, so _callers_bed keeps it to its own garden.
    return connect(caller if isinstance(caller, User) else None)


def _callers_bed(db: Db, caller: User | CallingDevice, bed_id: int) -> Bed:
    """The bed, if the caller may see it: a user's own garden, or a device's."""
    bed = bed_or_404(db, bed_id)
    if isinstance(caller, CallingDevice) and bed.garden_id != caller.garden_id:
        raise HTTPException(404, f"Bed {bed_id} not found")
    return bed


def _shrink(frame: Frame) -> Frame:
    height, width = frame.image.shape[:2]
    scale = MAX_SIDE_PX / max(height, width)
    if scale >= 1:
        return frame
    size = (round(width * scale), round(height * scale))
    return Frame(
        cv2.resize(frame.image, size, interpolation=cv2.INTER_AREA), frame.meta
    )


def _analyse(frame: Frame, plant: PlantType) -> FrameResult:
    try:
        _ = load_model()
    except OSError as error:  # how transformers reports missing or gated weights
        if get_token() is None:
            raise HTTPException(503, SETUP_HINT) from error
        first_line = str(error).strip().splitlines()[0]
        raise HTTPException(503, f"Couldn't load SAM 3: {first_line}") from error
    with _analysis_lock:
        return analyse_frame(frame, plant, fruit_anywhere=DEMO_PROPS)


def _found_fruit(result: FrameResult) -> bool:
    """Whether a fruit analysis (Ripeness, FruitCount) outlined any fruit; only they have regions."""
    return any(analysis.regions for analysis in result.analyses.values())
