"""Plant health analysis, backed by the aerobloom_processing package."""

from typing import Annotated

from aerobloom_processing import DEFAULT_PROMPT, FrameResult, analyse_frame, decode_image
from fastapi import APIRouter, Form, HTTPException, UploadFile

router = APIRouter(prefix="/api/processing", tags=["processing"])


# Sync on purpose: FastAPI runs it in a worker thread, so analysis doesn't block the server.
@router.post("/frames", response_model=FrameResult)
def analyse_uploaded_frame(
    image: UploadFile,
    prompt: Annotated[
        str,
        Form(
            min_length=1,
            max_length=100,
            description='What to look for, such as "plant" or "tomato plant".',
        ),
    ] = DEFAULT_PROMPT,
):
    """Analyse one camera frame, such as a snapshot from the /camera page."""
    try:
        frame = decode_image(image.file.read(), source=image.filename or "upload")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return analyse_frame(frame, prompt)
