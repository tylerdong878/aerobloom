"""Plant stress from the colour of its leaves.

A first, explainable measure until there's a trained model: the share of a plant's
visible area that has turned yellow or brown instead of green. Yellowing (chlorosis) and
browning (necrosis) are the visible signs of drought, nutrient and disease stress.
Wilting isn't a colour change, so a drooping plant that's still green scores low.
"""

import cv2
import numpy as np

# OpenCV hue runs 0-179 (half degrees). Leaf greens, from yellow-green to blue-green.
GREEN_HUE = (32, 90)
MIN_SATURATION = 45  # greyer than this isn't a leaf colour: dead tissue, soil, glare
SHADOW_VALUE = 40  # darker pixels are in shadow; their hue is noise, so they're skipped
GLARE = (225, 40)  # brighter and greyer than this: light reflecting off a leaf
FULL_SCALE = 0.5  # the discoloured share of the plant that scores 1.0


def stress_score(image: np.ndarray, mask: np.ndarray) -> float:
    """0 for a plant that's entirely green, rising to 1 once half of it is discoloured.

    `image` is BGR, as OpenCV loads it; `mask` is a bool array of the same size.
    """
    return min(1.0, discoloured_share(image, mask) / FULL_SCALE)


def discoloured_share(image: np.ndarray, mask: np.ndarray) -> float:
    """The share of the plant's lit pixels that aren't green, 0-1."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    lit = mask & (value >= SHADOW_VALUE)
    lit &= ~((value > GLARE[0]) & (saturation < GLARE[1]))
    total = int(lit.sum())
    if total == 0:
        return 0.0
    green = (hue >= GREEN_HUE[0]) & (hue <= GREEN_HUE[1]) & (saturation >= MIN_SATURATION)
    return 1 - int((lit & green).sum()) / total
