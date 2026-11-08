"""Plant health analysis for drone photos and videos."""

from .frames import Frame, decode_image
from .health import stress_score
from .models import FrameMeta, FrameResult, InspectionResult, Plant
from .pipeline import analyse_frame, iter_results, run
from .segment import CHECKPOINT, DEFAULT_PROMPT, device, is_loaded
from .segment import load as load_model

__all__ = [
    "CHECKPOINT",
    "DEFAULT_PROMPT",
    "Frame",
    "FrameMeta",
    "FrameResult",
    "InspectionResult",
    "Plant",
    "analyse_frame",
    "decode_image",
    "device",
    "is_loaded",
    "iter_results",
    "load_model",
    "run",
    "stress_score",
]
