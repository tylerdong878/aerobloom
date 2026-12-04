"""Results of an inspection, shared with the backend and dashboard.

These are the contract between processing and everything that consumes it: the backend
can return them directly as FastAPI response models.
"""

from typing import Literal

from pydantic import BaseModel, computed_field

# A mask traced as polygons of (x, y) pixel points, one polygon per separate piece.
# Compact enough to send for every frame.
type Outline = list[list[tuple[int, int]]]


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
    outline: Outline
    area_frac: float  # share of the frame the plant covers
    confidence: float  # 0-1, how sure the segmenter is that this is a plant


# How the dashboard shows an analysis over time:
#   trend      each metric as a line, such as canopy area
#   breakdown  the metrics as parts of one whole, such as fruit per ripeness stage
#   palette    the metrics as shares of one whole, each drawn in the colour the photo
#              actually had for it (its swatch), such as the leaves' colours
type Display = Literal["trend", "breakdown", "palette"]


class Grade(BaseModel):
    """A finer grade within a metric, such as the USDA's breaker within green."""

    key: str
    label: str


class Metric(BaseModel):
    """One number an analysis reports, described so the dashboard can show it without
    knowing anything about the analysis."""

    key: str
    label: str
    unit: str = ""  # such as "cm²" or "%"; empty for a count
    # Finer grades the metric's regions are labelled with, least first; often none
    grades: list[Grade] = []


class AnalysisInfo(BaseModel):
    """What an analysis measures, for the dashboard to lay out before any results exist."""

    key: str
    label: str
    description: str
    display: Display
    metrics: list[Metric]


class PlantTypeInfo(BaseModel):
    """A plant a bed can grow, and the analyses its photos get."""

    key: str
    name: str
    analyses: list[AnalysisInfo]


class Region(BaseModel):
    """Part of the photo an analysis measured, such as one tomato."""

    metric: str  # key of the metric it counts towards, such as a ripeness stage
    outline: Outline
    grade: str | None = None  # key of its Metric.grades entry, when the metric has them
    # What was measured of it, such as the percentage of a fruit turned from green
    value: float | None = None


class Swatch(BaseModel):
    """The colour part of the photo actually was, such as the leaves in one hue band."""

    colour: str  # "#rrggbb"
    name: str  # what it looks like, such as "dark olive" or "light yellow-green"


class AnalysisResult(BaseModel):
    version: int  # of the analysis code, so results from older code can be told apart
    metrics: dict[str, float | None]  # by Metric.key; None when it couldn't be measured
    regions: list[Region] = []
    # By Metric.key, for a palette: the colour each metric's share of the photo had
    swatches: dict[str, Swatch] = {}
    note: str | None = None  # why something couldn't be measured, for the dashboard


class FrameResult(BaseModel):
    meta: FrameMeta
    width: int  # frame size in pixels, the space every outline's coordinates are in
    height: int
    plants: list[Plant]
    # From the AprilTag in the photo; None when there's no tag to measure against
    scale_mm_per_px: float | None = None
    analyses: dict[str, AnalysisResult] = {}  # by AnalysisInfo.key


class InspectionResult(BaseModel):
    frames: list[FrameResult]

    @computed_field
    @property
    def plant_count(self) -> int:
        """Plants summed over all frames; one plant seen in several frames counts each time."""
        return sum(len(frame.plants) for frame in self.frames)
