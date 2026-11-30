"""Plant analysis, backed by the aerobloom_processing package."""

from typing import Annotated

from aerobloom_processing import (
    CHECKPOINT,
    OTHER,
    PLANT_TYPES,
    FrameResult,
    analyse_frame,
    decode_image,
    device,
    is_loaded,
)
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from huggingface_hub import get_token, try_to_load_from_cache
from pydantic import BaseModel

from auth import current_user
from config import DEMO_PROPS
from routers.plants import PlantKey

router = APIRouter(
    prefix="/api/processing", tags=["processing"], dependencies=[Depends(current_user)]
)


class ModelStatus(BaseModel):
    signed_in: (
        bool  # a Hugging Face token is saved; the gated weights need one to download
    )
    downloaded: bool  # the weights are already on this machine
    loaded: bool  # in memory, so the next analysis starts right away
    device: str  # "cuda", "mps" or "cpu"


@router.get("/status", response_model=ModelStatus)
def model_status():
    """Whether SAM 3 is ready, so the dashboard can say what the first photo will wait for."""
    return ModelStatus(
        signed_in=get_token() is not None,
        downloaded=isinstance(try_to_load_from_cache(CHECKPOINT, "config.json"), str),
        loaded=is_loaded(),
        device=device(),
    )


# Sync on purpose: FastAPI runs it in a worker thread, so analysis doesn't block the server.
@router.post("/frames", response_model=FrameResult)
def analyse_uploaded_frame(
    image: UploadFile,
    plant: Annotated[
        PlantKey, Form(description="What's growing, which decides the analyses.")
    ] = OTHER.key,
):
    """Analyse one camera frame without saving it, such as for trying out an analysis."""
    try:
        frame = decode_image(image.file.read(), source=image.filename or "upload")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return analyse_frame(frame, PLANT_TYPES[plant], fruit_anywhere=DEMO_PROPS)
