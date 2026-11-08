"""The processing entry point: media in, plant results out.

The CLI, the backend and a future ROS node all call into here, so none of them hold
processing logic of their own.
"""

from collections.abc import Iterable, Iterator
from pathlib import Path

import cv2
import numpy as np

from . import frames, health, segment
from .frames import Frame
from .models import BoundingBox, FrameResult, InspectionResult, Plant
from .segment import DEFAULT_PROMPT, Detection

# How far, in pixels, a simplified outline may stray from the mask edge. Invisible on
# screen, and cuts the points sent per plant several-fold.
OUTLINE_TOLERANCE_PX = 1.5


def run(
    inputs: Iterable[Path], frame_interval_s: float = 1.0, prompt: str = DEFAULT_PROMPT
) -> InspectionResult:
    """Analyse photos, videos and folders of them."""
    return InspectionResult(frames=list(iter_results(inputs, frame_interval_s, prompt)))


def iter_results(
    inputs: Iterable[Path], frame_interval_s: float = 1.0, prompt: str = DEFAULT_PROMPT
) -> Iterator[FrameResult]:
    """Like `run`, but yields each frame's result as soon as it's ready."""
    for frame in frames.load(inputs, frame_interval_s):
        yield analyse_frame(frame, prompt)


def analyse_frame(frame: Frame, prompt: str = DEFAULT_PROMPT) -> FrameResult:
    """Analyse one frame. Use this directly for live frames, such as from ROS or a camera.

    `prompt` is what SAM 3 looks for, such as "plant" or "tomato plant".
    """
    detections = segment.find_plants(frame.image, prompt)
    height, width = frame.image.shape[:2]
    return FrameResult(
        meta=frame.meta,
        width=width,
        height=height,
        plants=[_to_plant(detection, frame.image) for detection in detections],
    )


def _to_plant(detection: Detection, image: np.ndarray) -> Plant:
    mask = detection.mask.astype(np.uint8)
    x, y, width, height = cv2.boundingRect(mask)
    return Plant(
        bbox=BoundingBox(x=x, y=y, width=width, height=height),
        outline=_outline(mask),
        area_frac=float(detection.mask.mean()),
        confidence=detection.confidence,
        stress=health.stress_score(image, detection.mask),
    )


def _outline(mask: np.ndarray) -> list[list[tuple[int, int]]]:
    """The mask's outer edges as simplified polygons, skipping specks too small to draw."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polygons = (cv2.approxPolyDP(c, OUTLINE_TOLERANCE_PX, closed=True) for c in contours)
    return [
        [(int(x), int(y)) for x, y in polygon.reshape(-1, 2)]
        for polygon in polygons
        if len(polygon) >= 3
    ]
