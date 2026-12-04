"""One photo, prepared once and shared by every analysis that runs on it.

Analyses ask the scene for what they need: the plant's mask, the scale, colours, or the
masks of anything SAM 3 can find by name. Each is worked out on first use and then
reused, so two analyses looking for "tomato" cost one pass of the model.
"""

from collections.abc import Callable
from functools import cached_property

import cv2
import numpy as np

from . import masks, segment
from .calibration import Calibration, calibrate
from .segment import Detection

# Pixels too dark or too washed-out to have a meaningful colour: shadows, and glare
# off shiny leaves and fruit.
MIN_BRIGHTNESS = 40  # of 255, HSV value
MIN_SATURATION = 30  # of 255
# A pixel too pale to have a hue and brighter than this is glare, not a pale surface
GLARE = 250  # of 255, HSV value
# How close a fruit has to come to a plant to count as on it, as a share of the photo's
# longer side (about 3 cm in the drone's photos): enough to bridge a stalk SAM 3 left out
# of both, too little to reach fruit on a table or another bed.
TOUCH_MARGIN = 0.03
# A detection with this much of it inside another is part of that one. SAM 3 sometimes
# returns a mask around two touching tomatoes as well as one for each of them, or the
# same tomato twice.
INSIDE = 0.8

type Segmenter = Callable[[np.ndarray, str], list[Detection]]


class Scene:
    def __init__(
        self,
        image: np.ndarray,
        plant_prompt: str,
        segmenter: Segmenter = segment.find,
        fruit_anywhere: bool = False,
    ):
        """`image` is BGR. `plant_prompt` is what SAM 3 looks for as the whole plant.
        `fruit_anywhere`: for demos with fruit props and no plant, `on_plants` returns
        everything found, plant or not, so a stray "plant" (the box's edge, a weed) can't
        filter the props out."""
        self.image = image
        self._plant_prompt = plant_prompt
        self._segmenter = segmenter
        self._fruit_anywhere = fruit_anywhere
        self._found: dict[str, list[Detection]] = {}

    def find(self, prompt: str) -> list[Detection]:
        """Everything SAM 3 finds for `prompt` in the photo, such as "tomato"."""
        if prompt not in self._found:
            self._found[prompt] = self._segmenter(self.image, prompt)
        return self._found[prompt]

    def mask_of(self, prompt: str) -> np.ndarray:
        """Every pixel of everything found for `prompt`, as one mask."""
        return masks.union((d.mask for d in self.find(prompt)), self.image.shape)

    def on_plants(self, prompt: str) -> list[Detection]:
        """What `find` finds for `prompt`, such as "tomato", that's on one of the plants,
        one detection per thing (see `distinct`), for counting fruit.

        On a plant means it touches one, give or take TOUCH_MARGIN. That keeps fruit
        hanging below the leaves or among them, as SAM 3 can leave the fruit and its stalk
        out of the plant, and leaves out a basket of picked fruit, or anything else in the
        background. With `fruit_anywhere`, everything found."""
        found = distinct(self.find(prompt))
        if self._fruit_anywhere:
            return found
        if not self.plants:
            return []
        near = self._near_plants
        return [each for each in found if (each.mask & near).any()]

    @cached_property
    def _near_plants(self) -> np.ndarray:
        """The plants, grown by TOUCH_MARGIN: whatever overlaps this touches a plant."""
        margin = round(TOUCH_MARGIN * max(self.image.shape[:2]))
        return masks.grow(self.plant_mask, margin)

    @property
    def plants(self) -> list[Detection]:
        return self.find(self._plant_prompt)

    @cached_property
    def plant_mask(self) -> np.ndarray:
        return self.mask_of(self._plant_prompt)

    @cached_property
    def calibration(self) -> Calibration | None:
        return calibrate(self.image)

    @property
    def mm_per_px(self) -> float | None:
        return self.calibration.mm_per_px if self.calibration else None

    @cached_property
    def balanced(self) -> np.ndarray:
        """The photo (BGR), colour-corrected against the tag when there is one."""
        return self.calibration.balance(self.image) if self.calibration else self.image

    @cached_property
    def hsv(self) -> np.ndarray:
        """The balanced photo in HSV (OpenCV's ranges: hue 0-179, saturation and value
        0-255)."""
        return cv2.cvtColor(self.balanced, cv2.COLOR_BGR2HSV)

    def coloured(self, mask: np.ndarray, pale: bool = False) -> np.ndarray:
        """The pixels of `mask` that have a meaningful colour, as a mask.

        With `pale`, also the ones too pale to have a hue (but not glare), such as an unripe
        strawberry's white flesh. Their hue means nothing: check saturation before using it.
        """
        value, saturation = self.hsv[..., 2], self.hsv[..., 1]
        usable = saturation >= MIN_SATURATION
        if pale:
            usable |= value < GLARE
        return mask & (value >= MIN_BRIGHTNESS) & usable

    def colours(self, mask: np.ndarray, pale: bool = False) -> np.ndarray:
        """HSV of the pixels in `mask` that have a meaningful colour (see `coloured`), one
        row per pixel."""
        return self.hsv[self.coloured(mask, pale)]


def distinct(found: list[Detection]) -> list[Detection]:
    """`found` with one detection per thing, in the same order, for counting fruit.

    SAM 3 sometimes returns the same fruit more than once, or a mask around two touching
    fruit as well as one for each of them. In turn this drops:

    1. copies: masks mostly inside each other, keeping the larger (the earlier, if as large)
    2. clusters: a mask that two or more others make up most of, unless SAM 3 is surer of
       it than of every one of them, when they're pieces of it instead. Two halves of one
       tomato and two touching tomatoes look alike, so confidence decides; a tie counts
       them as separate fruit, the case seen in practice.
    3. pieces: a mask mostly inside a larger one that's kept

    A tomato a leaf cuts in two is one detection already: its mask is in pieces, but it's
    one mask, so it isn't affected.
    """
    areas = [int(each.mask.sum()) for each in found]
    everything = range(len(found))
    dropped: set[int] = set()

    def inside(part: int, whole: int) -> bool:
        overlap = np.count_nonzero(found[part].mask & found[whole].mask)
        return areas[part] > 0 and overlap >= INSIDE * areas[part]

    def larger(one: int, other: int) -> bool:
        return (areas[one], -one) > (areas[other], -other)

    def kept() -> list[int]:
        return [i for i in everything if i not in dropped]

    for copy in everything:
        if any(
            other != copy
            and other not in dropped
            and inside(copy, other)
            and inside(other, copy)
            and larger(other, copy)
            for other in everything
        ):
            dropped.add(copy)

    for whole in kept():
        parts = [i for i in kept() if i != whole and inside(i, whole)]
        if len(parts) < 2:
            continue
        covered = masks.union((found[i].mask for i in parts), found[whole].mask.shape)
        mostly = np.count_nonzero(covered & found[whole].mask) >= INSIDE * areas[whole]
        surer = found[whole].confidence > max(found[i].confidence for i in parts)
        if mostly and not surer:
            dropped.add(whole)

    for piece in kept():
        if any(
            whole != piece and larger(whole, piece) and inside(piece, whole)
            for whole in kept()
        ):
            dropped.add(piece)
    return [each for i, each in enumerate(found) if i not in dropped]
