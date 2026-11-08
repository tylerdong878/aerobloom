"""Results of an inspection, shared with the backend and dashboard.

These are the contract between processing and everything that consumes it: the backend
can return them directly as FastAPI response models.
"""

from pydantic import BaseModel, computed_field


class BoundingBox(BaseModel):
    """Pixel coordinates of the top-left corner, plus size."""

    x: int
    y: int
    width: int
    height: int


class FrameMeta(BaseModel):
    """Where a frame came from, and the drone's state when it was captured, if known."""

    source: str
    time_s: float | None = None  # position in the video; None for photos

    # Drone telemetry, filled in once the ROS side provides it.
    height_m: float | None = None
    pitch_deg: float | None = None
    roll_deg: float | None = None
    yaw_deg: float | None = None


class Plant(BaseModel):
    bbox: BoundingBox
    # The segmentation mask traced as polygons of (x, y) pixel points; one polygon per
    # separate piece of the plant. Compact enough to send for every frame.
    outline: list[list[tuple[int, int]]]
    area_frac: float  # share of the frame the plant covers
    confidence: float  # 0-1, how sure the segmenter is that this is a plant
    stress: float  # 0 healthy to 1 severe, from leaf colour; see health.py


class FrameResult(BaseModel):
    meta: FrameMeta
    width: int  # frame size in pixels, the space bbox and outline coordinates are in
    height: int
    plants: list[Plant]

    @computed_field
    @property
    def stress(self) -> float | None:
        """Stress over every plant in the frame, weighted by size. None if there are none."""
        area = sum(plant.area_frac for plant in self.plants)
        if area == 0:
            return None
        return sum(plant.stress * plant.area_frac for plant in self.plants) / area


class InspectionResult(BaseModel):
    frames: list[FrameResult]

    @computed_field
    @property
    def plant_count(self) -> int:
        """Plants summed over all frames; one plant seen in several frames counts each time."""
        return sum(len(frame.plants) for frame in self.frames)
