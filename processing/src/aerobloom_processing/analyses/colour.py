"""The colour of the leaves: yellowing and browning show stress before anything else does.

Shares are of the leaves' visible surface, after the photo is colour-corrected against
the AprilTag, so they can be compared from one flight to the next.
"""

import numpy as np

from ..models import AnalysisResult, Metric
from ..scene import Scene
from .base import Analysis

# Hue bands in OpenCV's 0-179 range (half of degrees). Anything outside both, such as
# brown, orange, red or purple, counts as discoloured.
GREEN_HUES = (33, 90)  # yellow-green through blue-green
YELLOW_HUES = (20, 33)

METRICS = [
    Metric(key="green_pct", label="Green", unit="%"),
    Metric(key="yellow_pct", label="Yellowing", unit="%"),
    Metric(key="discoloured_pct", label="Brown or other", unit="%"),
]


class LeafColour(Analysis):
    key = "leaf_colour"
    label = "Leaf colour"
    description = "How much of the plant's leaves are green, yellowing, or brown."
    display = "breakdown"

    def __init__(self, exclude: tuple[str, ...] = ()):
        """`exclude`: what SAM 3 should cut out of the plant as not leaves, such as fruit."""
        self.exclude = exclude

    def metrics(self) -> list[Metric]:
        return METRICS

    def run(self, scene: Scene) -> AnalysisResult:
        leaves = scene.plant_mask.copy()
        for prompt in self.exclude:
            leaves &= ~scene.mask_of(prompt)
        hues = scene.colours(leaves)[:, 0]
        if hues.size == 0:
            return self.unmeasured("No leaves found in the photo.")

        green = _share(hues, GREEN_HUES)
        yellow = _share(hues, YELLOW_HUES)
        return self.result(
            {
                "green_pct": round(green, 1),
                "yellow_pct": round(yellow, 1),
                "discoloured_pct": round(100 - green - yellow, 1),
            }
        )


def _share(hues: np.ndarray, band: tuple[int, int]) -> float:
    """Percentage of `hues` within [low, high)."""
    low, high = band
    return float(((hues >= low) & (hues < high)).mean() * 100)
