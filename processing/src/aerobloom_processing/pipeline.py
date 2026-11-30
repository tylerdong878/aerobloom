"""The processing entry point: media in, plant results out.

The CLI, the backend and a future ROS node all call into here, so none of them hold
processing logic of their own.
"""

from collections.abc import Iterable, Iterator
from pathlib import Path

import cv2
import numpy as np

from . import frames, masks
from .frames import Frame
from .models import BoundingBox, FrameResult, InspectionResult, Plant
from .plants import OTHER, PlantType
from .scene import Scene
from .segment import Detection


def run(
    inputs: Iterable[Path], plant: PlantType = OTHER, frame_interval_s: float = 1.0
) -> InspectionResult:
    """Analyse photos, videos and folders of them."""
    return InspectionResult(frames=list(iter_results(inputs, plant, frame_interval_s)))


def iter_results(
    inputs: Iterable[Path], plant: PlantType = OTHER, frame_interval_s: float = 1.0
) -> Iterator[FrameResult]:
    """Like `run`, but yields each frame's result as soon as it's ready."""
    for frame in frames.load(inputs, frame_interval_s):
        yield analyse_frame(frame, plant)


def analyse_frame(
    frame: Frame, plant: PlantType = OTHER, fruit_anywhere: bool = False
) -> FrameResult:
    """Find the plants in one frame and run the plant type's analyses on it. Use this
    directly for live frames, such as from ROS or a camera. `fruit_anywhere`: count fruit
    anywhere in the photo, on a plant or not, for demos with props (see Scene)."""
    scene = Scene(frame.image, plant.prompt, fruit_anywhere=fruit_anywhere)
    height, width = frame.image.shape[:2]
    return FrameResult(
        meta=frame.meta,
        width=width,
        height=height,
        plants=[_to_plant(detection) for detection in scene.plants],
        scale_mm_per_px=scene.mm_per_px,
        analyses={analysis.key: analysis.run(scene) for analysis in plant.analyses},
    )


def _to_plant(detection: Detection) -> Plant:
    x, y, width, height = cv2.boundingRect(detection.mask.astype(np.uint8))
    return Plant(
        bbox=BoundingBox(x=x, y=y, width=width, height=height),
        outline=masks.outline(detection.mask),
        area_frac=float(detection.mask.mean()),
        confidence=detection.confidence,
    )
