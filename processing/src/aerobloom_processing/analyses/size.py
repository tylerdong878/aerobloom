"""How big the fruit are getting: whether they're still sizing up, as the fruit count
can't tell.

Each fruit's size is the diameter of a circle with its visible area, measured against the
AprilTag, and the photo's figure is their average. Leaves hide part of some fruit, which
then read smaller than they are, so the average is "as seen from the drone": comparable
from one flight to the next rather than the size a ruler would give. It suits round
fruit; a cucumber's length says more than its area.
"""

import math

from ..models import AnalysisResult, Metric
from ..scene import Scene
from .base import Analysis
from .ripeness import MIN_FRUIT_PIXELS

METRIC = "mean_diameter_cm"
MM_PER_CM = 10


class FruitSize(Analysis):
    key = "fruit_size"
    label = "Fruit size"
    description = (
        "The visible fruit's average diameter, measured against the AprilTag. Fruit "
        "partly behind leaves reads smaller, so follow the trend more than the figure."
    )
    display = "trend"
    version = 2  # 2: a fruit found three times, or with pieces of it, counts once

    def __init__(self, fruit: str):
        """`fruit`: what SAM 3 looks for, such as "tomato"."""
        self.fruit = fruit

    def metrics(self) -> list[Metric]:
        return [Metric(key=METRIC, label="Average diameter", unit="cm")]

    def run(self, scene: Scene) -> AnalysisResult:
        if scene.mm_per_px is None:
            return self.unmeasured(
                "No AprilTag in the photo, so there's no scale to measure with."
            )
        areas = [
            int(found.mask.sum())
            for found in scene.on_plants(self.fruit)
            if found.mask.sum() >= MIN_FRUIT_PIXELS
        ]
        if not areas:
            return self.unmeasured(f"No {self.fruit} found in the photo.")
        diameters = [
            2 * math.sqrt(pixels / math.pi) * scene.mm_per_px / MM_PER_CM
            for pixels in areas
        ]
        return self.result({METRIC: round(sum(diameters) / len(diameters), 1)})
