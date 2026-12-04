"""Count the fruit, for plants picked while still green, so colour says nothing about
when to pick them: cucumbers, zucchini, beans.

Only the fruit facing the camera is seen, and leaves hide some, so the count is "as seen
from the drone": comparable from one flight to the next rather than the plant's total.
"""

from .. import masks
from ..models import AnalysisResult, Metric, Region
from ..scene import Scene
from .base import Analysis
from .ripeness import MIN_FRUIT_PIXELS

METRIC = "fruit"


class FruitCount(Analysis):
    key = "fruit_count"
    label = "Fruit"
    description = "Fruit visible in the photo, counted one by one."
    display = "trend"
    # 2: fruit counts if it touches a plant, not if its centre is in the plant's box
    # 3: a fruit SAM 3 found twice, or a mask around several, counts once
    # 4: a fruit found three times, or with pieces of it, still counts once
    version = 4
    counts_fruit = True

    def __init__(self, fruit: str, label: str):
        """`fruit`: what SAM 3 looks for, such as "cucumber". `label`: what the count
        is of, such as "Cucumbers"."""
        self.fruit = fruit
        self.count_label = label

    def metrics(self) -> list[Metric]:
        return [Metric(key=METRIC, label=self.count_label)]

    def run(self, scene: Scene) -> AnalysisResult:
        # Too small to be fruit: SAM 3's stray hits, and fruit too far off to make out
        regions = [
            Region(metric=METRIC, outline=masks.outline(found.mask))
            for found in scene.on_plants(self.fruit)
            if found.mask.sum() >= MIN_FRUIT_PIXELS
        ]
        note = None if regions else f"No {self.fruit} found in the photo."
        return self.result({METRIC: len(regions)}, regions, note)
