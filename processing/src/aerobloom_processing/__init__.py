"""Plant analysis for drone photos and videos."""

from .frames import Frame, decode_image
from .models import (
    AnalysisInfo,
    AnalysisResult,
    FrameMeta,
    FrameResult,
    InspectionResult,
    Metric,
    Plant,
    PlantTypeInfo,
    Region,
)
from .pipeline import analyse_frame, iter_results, run
from .plants import OTHER, PLANT_TYPES, PlantType, plant_type
from .segment import CHECKPOINT, device, is_loaded
from .segment import load as load_model

__all__ = [
    "CHECKPOINT",
    "OTHER",
    "PLANT_TYPES",
    "AnalysisInfo",
    "AnalysisResult",
    "Frame",
    "FrameMeta",
    "FrameResult",
    "InspectionResult",
    "Metric",
    "Plant",
    "PlantType",
    "PlantTypeInfo",
    "Region",
    "analyse_frame",
    "decode_image",
    "device",
    "is_loaded",
    "iter_results",
    "load_model",
    "plant_type",
    "run",
]
