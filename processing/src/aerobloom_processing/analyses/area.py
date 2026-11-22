"""How much space the plant takes up: the standard plant-growth measure from photos."""

from ..models import AnalysisResult, Metric
from ..scene import Scene
from .base import Analysis

MM2_PER_CM2 = 100


class CanopyArea(Analysis):
    """The plant's area as the camera sees it (projected leaf area), in cm².

    Measured at the AprilTag's distance, so it's approximate if the plant stands well in
    front of or behind the tag, but comparable from one flight to the next.
    """

    key = "canopy_area"
    label = "Canopy area"
    description = (
        "How much area the plant covers in the photo, measured against the AprilTag."
    )
    display = "trend"

    def metrics(self) -> list[Metric]:
        return [Metric(key="canopy_cm2", label="Canopy", unit="cm²")]

    def run(self, scene: Scene) -> AnalysisResult:
        if scene.mm_per_px is None:
            return self.unmeasured(
                "No AprilTag in the photo, so there's no scale to measure with."
            )
        if not scene.plants:
            return self.unmeasured("No plant found in the photo.")
        pixels = int(scene.plant_mask.sum())
        area_cm2 = pixels * scene.mm_per_px**2 / MM2_PER_CM2
        return self.result({"canopy_cm2": round(area_cm2, 1)})
