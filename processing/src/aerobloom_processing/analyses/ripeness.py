"""Count the fruit by ripeness stage, judged by colour.

SAM 3 finds each fruit; its stage comes from how much of its visible surface has turned
from green, which is how the USDA grades tomato ripeness. Only the side facing the
camera is seen, so a stage is "as seen from the drone".
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .. import masks
from ..models import AnalysisResult, Metric, Region
from ..scene import Scene
from .base import Analysis

# Hues (OpenCV's 0-179) of a fruit's surface that has turned from green: tan-yellow
# through orange and red to pink. Unripe fruit is yellow-green or greener.
TURNED_BELOW = 25
TURNED_FROM = 150
# Fewer usable pixels than this and a fruit is too small, dark or glary to judge
MIN_FRUIT_PIXELS = 30


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    max_turned_pct: float  # most of the surface that can have turned for this stage


# The USDA's six colour classes of tomato, grouped into what a gardener acts on:
#   green     USDA green and breaker: up to 10% turned
#   ripening  turning and pink: up to 60%
#   ripe      light red and red: ready to pick
TOMATO_STAGES = (
    Stage("green", "Green", 10),
    Stage("ripening", "Ripening", 60),
    Stage("ripe", "Ripe", 100),
)


class Ripeness(Analysis):
    key = "ripeness"
    label = "Ripeness"
    description = "Fruit counted by ripeness stage, judged by how much of each has turned from green."
    display = "breakdown"

    def __init__(self, fruit: str, stages: Sequence[Stage]):
        """`fruit`: what SAM 3 looks for, such as "tomato". `stages`: least ripe first."""
        self.fruit = fruit
        self.stages = stages

    def metrics(self) -> list[Metric]:
        return [Metric(key=s.key, label=s.label) for s in self.stages]

    def run(self, scene: Scene) -> AnalysisResult:
        regions = []
        for fruit in scene.find(self.fruit):
            hues = scene.colours(fruit.mask)[:, 0]
            if hues.size < MIN_FRUIT_PIXELS:
                continue
            stage = stage_for(turned_pct(hues), self.stages)
            regions.append(Region(metric=stage.key, outline=masks.outline(fruit.mask)))

        counts = Counter(region.metric for region in regions)
        note = None if regions else f"No {self.fruit} found in the photo."
        return self.result({s.key: counts[s.key] for s in self.stages}, regions, note)


def turned_pct(hues: np.ndarray) -> float:
    """Percentage of a fruit's surface that has turned from green."""
    return float(((hues < TURNED_BELOW) | (hues >= TURNED_FROM)).mean() * 100)


def stage_for(turned: float, stages: Sequence[Stage]) -> Stage:
    """The least ripe stage that allows this much turned surface."""
    return next((s for s in stages if turned <= s.max_turned_pct), stages[-1])
