"""Count the fruit by ripeness stage, judged by colour.

SAM 3 finds each fruit; its stage comes from how much of its visible surface has turned
from green, which is how the USDA grades tomato and strawberry ripeness. Only the side
facing the camera is seen, so a stage is "as seen from the drone".
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .. import masks
from ..models import AnalysisResult, Grade, Metric, Region
from ..scene import MIN_SATURATION, Scene
from .base import Analysis

# Hues (OpenCV's 0-179) of a fruit's surface that has turned from green: tan-yellow
# through orange and red to pink. Unripe fruit is yellow-green or greener.
TURNED_BELOW = 25
TURNED_FROM = 150
# Peppers can ripen yellow, so for them yellow counts as turned too (as in LeafColour,
# yellow ends where yellow-green begins).
YELLOW_TURNED_BELOW = 33
# Fewer usable pixels than this and a fruit is too small, dark or glary to judge
MIN_FRUIT_PIXELS = 30


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    max_turned_pct: float  # most of the surface that can have turned for this stage
    # Finer grades within the stage, least ripe first, each a Stage of its own
    grades: tuple["Stage", ...] = ()


# The USDA's six colour classes of tomato, grouped into what a gardener acts on:
#   green     USDA green and breaker: up to 10% turned
#   ripening  turning and pink: up to 60%
#   ripe      light red and red: ready to pick
# A tomato picked at breaker or later ripens indoors as well as on the vine. "Green" is
# allowed a little turned surface, as a stalk or a reflection can read as turned.
TOMATO_STAGES = (
    Stage(
        "green",
        "Green",
        10,
        grades=(Stage("green", "Green", 2), Stage("breaker", "Breaker", 10)),
    ),
    Stage(
        "ripening",
        "Ripening",
        60,
        grades=(Stage("turning", "Turning", 30), Stage("pink", "Pink", 60)),
    ),
    Stage(
        "ripe",
        "Ripe",
        100,
        grades=(Stage("light_red", "Light red", 90), Stage("red", "Red", 100)),
    ),
)

# The USDA grades strawberries by how much of the berry shows pink or red; one three
# quarters red or more is ready to pick. Unripe berries are white as well as green, so
# Ripeness needs pale_unripe for them: white has no hue, and would otherwise be left out.
STRAWBERRY_STAGES = (
    Stage("green", "Green", 10),
    Stage("ripening", "Ripening", 75),
    Stage("ripe", "Ripe", 100),
)

# Peppers are picked green, or left on the plant until they've fully changed colour,
# to red, orange or yellow. In between they're "breaking".
PEPPER_STAGES = (
    Stage("green", "Green", 10),
    Stage("ripening", "Colouring", 90),
    Stage("ripe", "Coloured", 100),
)


class Ripeness(Analysis):
    key = "ripeness"
    label = "Ripeness"
    description = "Fruit counted by ripeness stage, judged by how much of each has turned from green."
    display = "breakdown"
    # 2: fruit counts if it touches a plant, not if its centre is in the plant's box
    # 3: each fruit's percentage turned, and its grade within its stage
    # 4: a fruit SAM 3 found twice, or a mask around several, counts once
    # 5: a fruit found three times, or with pieces of it, still counts once
    version = 5
    counts_fruit = True

    def __init__(
        self,
        fruit: str,
        stages: Sequence[Stage],
        turned_below: int = TURNED_BELOW,
        pale_unripe: bool = False,
    ):
        """`fruit`: what SAM 3 looks for, such as "tomato". `stages`: least ripe first.
        `turned_below`: hues under this have turned from green, such as
        YELLOW_TURNED_BELOW for fruit that ripens yellow. `pale_unripe`: surface too pale
        to have a hue counts as not yet turned, for fruit that's white before it colours,
        such as strawberries. Otherwise it's left out, as on a tomato it's glare."""
        self.fruit = fruit
        self.stages = stages
        self.turned_below = turned_below
        self.pale_unripe = pale_unripe

    def metrics(self) -> list[Metric]:
        return [
            Metric(
                key=s.key,
                label=s.label,
                grades=[Grade(key=g.key, label=g.label) for g in s.grades],
            )
            for s in self.stages
        ]

    def run(self, scene: Scene) -> AnalysisResult:
        regions = []
        for fruit in scene.on_plants(self.fruit):
            pixels = scene.colours(fruit.mask, pale=self.pale_unripe)
            if len(pixels) < MIN_FRUIT_PIXELS:
                continue
            turned = turned_pct(pixels, self.turned_below)
            stage = stage_for(turned, self.stages)
            grade = stage_for(turned, stage.grades) if stage.grades else None
            regions.append(
                Region(
                    metric=stage.key,
                    outline=masks.outline(fruit.mask),
                    grade=grade.key if grade else None,
                    value=round(turned, 1),
                )
            )

        counts = Counter(region.metric for region in regions)
        note = None if regions else f"No {self.fruit} found in the photo."
        return self.result({s.key: counts[s.key] for s in self.stages}, regions, note)


def turned_pct(pixels: np.ndarray, below: int = TURNED_BELOW) -> float:
    """Percentage of a fruit's surface (its HSV pixels, from Scene.colours) that has
    turned from green. Pale pixels have no hue, so they haven't turned."""
    hue, saturation = pixels[:, 0], pixels[:, 1]
    turned = (saturation >= MIN_SATURATION) & ((hue < below) | (hue >= TURNED_FROM))
    return float(turned.mean() * 100)


def stage_for(turned: float, stages: Sequence[Stage]) -> Stage:
    """The least ripe stage that allows this much turned surface."""
    return next((s for s in stages if turned <= s.max_turned_pct), stages[-1])
