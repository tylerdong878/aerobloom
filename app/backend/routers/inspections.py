"""Inspection photos: find the plants with SAM 3, score their stress, keep the result.

Photos come from drone missions (the navigator saves maps/<map>/inspections/<stamp>/
<waypoint>.jpg, which the dashboard imports) or straight from a phone on a bed's page.
"""

import json
import sqlite3
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import cv2
from aerobloom_processing import (
    Frame,
    FrameResult,
    analyse_frame,
    decode_image,
    load_model,
)
from fastapi import APIRouter, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from huggingface_hub import get_token
from pydantic import BaseModel

from database import connect, media_dir
from routers.activity import record_event
from routers.garden import bed_or_404

router = APIRouter(prefix="/api", tags=["inspections"])

MAX_SIDE_PX = (
    1600  # bigger photos are shrunk first; SAM 3 works at about 1000 px anyway
)
JPEG_QUALITY = 88
# The same thresholds the dashboard colours beds by (app/frontend/lib/status.ts).
WATCH_STRESS = 0.4
FLAG_STRESS = 0.7

SETUP_HINT = (
    "SAM 3 isn't set up on the backend yet. Accept the licence at "
    "huggingface.co/facebook/sam3, run `uv run hf auth login` in app/backend, then try again."
)

# One analysis at a time, so uploads queue for the GPU instead of fighting over it.
_analysis_lock = threading.Lock()


class InspectedPlant(BaseModel):
    outline: list[list[tuple[int, int]]]  # polygons in image pixels
    stress: float
    confidence: float


class Inspection(BaseModel):
    id: int
    bed_id: int
    mission_id: int | None
    ts: datetime
    stress: float
    image_url: str | None
    source: str | None  # the photo's original file name
    width: int | None  # image size in pixels, the space plant outlines are in
    height: int | None
    plant_count: int | None
    plants: list[InspectedPlant]


def _inspection(row: sqlite3.Row) -> Inspection:
    return Inspection(
        id=row["id"],
        bed_id=row["bed_id"],
        mission_id=row["mission_id"],
        ts=datetime.fromisoformat(row["ts"]),
        stress=row["stress"],
        image_url=f"/api/inspections/{row['id']}/image" if row["image_path"] else None,
        source=row["source"],
        width=row["width"],
        height=row["height"],
        plant_count=row["plant_count"],
        plants=json.loads(row["plants"]) if row["plants"] else [],
    )


@router.get("/beds/{bed_id}/inspections", response_model=list[Inspection])
def bed_inspections(
    bed_id: int,
    days: int | None = Query(None, ge=1, le=365),
    limit: int = Query(8, ge=1, le=500),
):
    """With days: everything in that window, oldest first (for charts). Otherwise the latest few."""
    with connect() as db:
        _ = bed_or_404(db, bed_id)
        if days:
            since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
            rows = db.execute(
                "SELECT * FROM inspections WHERE bed_id = ? AND ts >= ? ORDER BY ts",
                (bed_id, since),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM inspections WHERE bed_id = ? ORDER BY ts DESC LIMIT ?",
                (bed_id, limit),
            ).fetchall()
    return [_inspection(r) for r in rows]


# Sync on purpose: FastAPI runs it in a worker thread, so analysis doesn't block the server.
@router.post("/beds/{bed_id}/inspections", response_model=Inspection, status_code=201)
def inspect_photo(
    bed_id: int,
    image: UploadFile,
    taken_at: Annotated[
        datetime | None,
        Form(description="When the photo was taken. Defaults to now."),
    ] = None,
):
    """Find the plants in a photo of this bed and score their stress.

    Well under a second on a GPU, tens of seconds on a CPU, and the first photo after a
    restart also waits for the model to load. A photo with no plants in it isn't saved.
    """
    name = image.filename or "photo.jpg"
    with connect() as db:
        _ = bed_or_404(db, bed_id)
    try:
        frame = _shrink(decode_image(image.file.read(), source=name))
    except ValueError as error:
        raise HTTPException(
            400, f"{name} isn't an image the backend can read."
        ) from error

    result = _analyse(frame)
    if result.stress is None:
        raise HTTPException(
            422, f"No plants found in {name}. Try a closer, brighter photo of the bed."
        )

    # Save the frame as analysed, so the outlines line up with it whatever the original was.
    ok, jpeg = cv2.imencode(
        ".jpg", frame.image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
    )
    if not ok:
        raise HTTPException(500, "Couldn't save the photo.")
    relative = f"inspections/{uuid.uuid4().hex}.jpg"
    path = media_dir() / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_bytes(jpeg.tobytes())

    stress = round(result.stress, 2)
    plants = [
        InspectedPlant(
            outline=plant.outline,
            stress=round(plant.stress, 3),
            confidence=round(plant.confidence, 3),
        ).model_dump()
        for plant in result.plants
    ]
    count = len(plants)
    try:
        with connect() as db:
            _ = bed_or_404(db, bed_id)  # it may have been deleted during the analysis
            cursor = db.execute(
                """INSERT INTO inspections
                   (bed_id, ts, stress, image_path, plant_count, plants, width, height, source)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    bed_id,
                    (taken_at or datetime.now(UTC)).astimezone(UTC).isoformat(),
                    stress,
                    relative,
                    count,
                    json.dumps(plants),
                    result.width,
                    result.height,
                    name,
                ),
            )
            record_event(
                db,
                "inspect",
                f"Photo {name}, {count} {'plant' if count == 1 else 'plants'}, stress {stress:.2f}",
                _verdict(stress),
                bed_id,
            )
            row = db.execute(
                "SELECT * FROM inspections WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return _inspection(row)


@router.get("/inspections/{inspection_id}/image", response_class=FileResponse)
def inspection_image(inspection_id: int):
    with connect() as db:
        row = db.execute(
            "SELECT image_path FROM inspections WHERE id = ?", (inspection_id,)
        ).fetchone()
    path = media_dir() / row["image_path"] if row and row["image_path"] else None
    if path is None or not path.is_file():
        raise HTTPException(404, "No image for this inspection")
    return FileResponse(path)


@router.delete("/inspections/{inspection_id}", status_code=204, response_class=Response)
def delete_inspection(inspection_id: int):
    """Removes the inspection and its photo, such as a blurry shot. History events stay."""
    with connect() as db:
        row = db.execute(
            "SELECT image_path FROM inspections WHERE id = ?", (inspection_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(404, f"Inspection {inspection_id} not found")
        _ = db.execute("DELETE FROM inspections WHERE id = ?", (inspection_id,))
    if row["image_path"]:
        (media_dir() / row["image_path"]).unlink(missing_ok=True)
    return Response(status_code=204)


def _shrink(frame: Frame) -> Frame:
    height, width = frame.image.shape[:2]
    scale = MAX_SIDE_PX / max(height, width)
    if scale >= 1:
        return frame
    size = (round(width * scale), round(height * scale))
    return Frame(
        cv2.resize(frame.image, size, interpolation=cv2.INTER_AREA), frame.meta
    )


def _analyse(frame: Frame) -> FrameResult:
    try:
        _ = load_model()
    except OSError as error:  # how transformers reports missing or gated weights
        if get_token() is None:
            raise HTTPException(503, SETUP_HINT) from error
        first_line = str(error).strip().splitlines()[0]
        raise HTTPException(503, f"Couldn't load SAM 3: {first_line}") from error
    with _analysis_lock:
        return analyse_frame(frame)


def _verdict(stress: float) -> str:
    if stress >= FLAG_STRESS:
        return "Flagged"
    return "Watching" if stress >= WATCH_STRESS else "Healthy"
