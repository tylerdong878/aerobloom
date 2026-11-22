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

type Segmenter = Callable[[np.ndarray, str], list[Detection]]


class Scene:
    def __init__(
        self,
        image: np.ndarray,
        plant_prompt: str,
        segmenter: Segmenter = segment.find,
    ):
        """`image` is BGR. `plant_prompt` is what SAM 3 looks for as the whole plant."""
        self.image = image
        self._plant_prompt = plant_prompt
        self._segmenter = segmenter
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
        """What `find` finds for `prompt`, such as "tomato", that's on one of the plants:
        its centre is inside a plant's bounding box. That leaves out a basket of picked
        fruit, or anything else in the background. A box rather than the plant's mask,
        as SAM 3 can leave the fruit out of the plant."""
        boxes = [box for p in self.plants if (box := masks.bounding_box(p.mask))]

        def on_a_plant(found: Detection) -> bool:
            point = masks.centre(found.mask)
            return point is not None and any(
                left <= point[0] <= right and top <= point[1] <= bottom
                for left, top, right, bottom in boxes
            )

        return [found for found in self.find(prompt) if on_a_plant(found)]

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
    def hsv(self) -> np.ndarray:
        """The photo in HSV (OpenCV's ranges: hue 0-179, saturation and value 0-255),
        colour-corrected against the tag when there is one."""
        balanced = (
            self.calibration.balance(self.image) if self.calibration else self.image
        )
        return cv2.cvtColor(balanced, cv2.COLOR_BGR2HSV)

    def colours(self, mask: np.ndarray, pale: bool = False) -> np.ndarray:
        """HSV of the pixels in `mask` that have a meaningful colour, one row per pixel.

        With `pale`, also the ones too pale to have a hue (but not glare), such as an unripe
        strawberry's white flesh. Their hue means nothing: check saturation before using it.
        """
        pixels = self.hsv[mask]
        value, saturation = pixels[:, 2], pixels[:, 1]
        usable = saturation >= MIN_SATURATION
        if pale:
            usable |= value < GLARE
        return pixels[(value >= MIN_BRIGHTNESS) & usable]
