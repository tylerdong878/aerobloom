"""Plant health analysis for drone photos and videos."""

from .frames import Frame, decode_image
from .models import FrameMeta, FrameResult, InspectionResult, Plant
from .pipeline import analyse_frame, iter_results, run
from .segment import DEFAULT_PROMPT

__all__ = [
    "DEFAULT_PROMPT",
    "Frame",
    "FrameMeta",
    "FrameResult",
    "InspectionResult",
    "Plant",
    "analyse_frame",
    "decode_image",
    "iter_results",
    "run",
]
