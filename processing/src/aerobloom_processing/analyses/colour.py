"""The colours of the leaves: yellowing and browning show stress before anything else does.

The leaves' visible surface is split into bands of hue, each reported as its share of
the leaves with the colour it actually had (its swatch), after the photo is
colour-corrected against the AprilTag. Nothing here decides what's healthy: purple basil
and red lettuce are fine as they are, so the dashboard shows the colours and how they
change, rather than a share that's "green".
"""

import cv2
import numpy as np

from ..models import AnalysisResult, Metric, Swatch
from ..scene import Scene
from .base import Analysis

# Degrees of CIELAB hue per band. CIELAB, unlike HSV, spaces hues about as evenly as we
# see them.
HUE_STEP = 15
# The bands in the order they're stacked, the same for every photo so they line up from
# one photo to the next: around the hue circle from blue-green, down through green,
# yellow, orange and red, to purple and blue.
BANDS = [(180 - i * HUE_STEP) % 360 for i in range(360 // HUE_STEP)]

# Lightness (CIELAB L, 0-100) and chroma (how colourful: a ripe lemon is about 70, most
# leaves 20-40) bounds for naming a swatch
DARK, LIGHT = 35, 70
MUTED = 40
GREYISH = 15


def hue_name(hue: float) -> str:
    """The plain name of a CIELAB hue angle in degrees."""
    for below, name in (
        (15, "pink"),
        (50, "red"),
        (80, "orange"),
        (105, "yellow"),
        (125, "yellow-green"),
        (170, "green"),
        (230, "teal"),
        (290, "blue"),
        (345, "purple"),
    ):
        if hue < below:
            return name
    return "pink"


def colour_name(lightness: float, chroma: float, hue: float) -> str:
    """What a CIELAB colour looks like, in words, such as "dark olive" or "tan"."""
    # Dark oranges and yellows are browns and olives; muted ones tans, khakis and sages
    if 50 <= hue < 125 and lightness < 45:
        base = "brown" if hue < 85 else "olive" if hue < 105 else "olive green"
        return f"dark {base}" if lightness < 25 else base
    if 50 <= hue < 105 and chroma < MUTED:
        return "tan" if hue < 85 else "khaki"
    if 105 <= hue < 125 and chroma < MUTED:
        return "olive" if lightness < 55 else "sage"
    base = hue_name(hue)
    if chroma < GREYISH:
        return f"greyish {base}"
    if lightness < DARK:
        return f"dark {base}"
    return f"light {base}" if lightness > LIGHT else base


def _key(start: int) -> str:
    return f"hue_{start:03d}"


METRICS = [
    Metric(
        key=_key(start),
        label=f"{hue_name(start + HUE_STEP / 2).capitalize()}, {start}-{start + HUE_STEP}°",
        unit="%",
    )
    for start in BANDS
]


class LeafColour(Analysis):
    key = "leaf_colour"
    label = "Leaf colour"
    description = "The leaves' colours, as a share of the leaves, from each photo."
    display = "palette"
    # 2: bands of hue with their colours, not green, yellowing and brown
    # 3: a hue that rounds to 360° is in the first band, not left out
    version = 3

    def __init__(self, exclude: tuple[str, ...] = ()):
        """`exclude`: what SAM 3 should cut out of the plant as not leaves, such as fruit."""
        self.exclude = exclude

    def metrics(self) -> list[Metric]:
        return METRICS

    def run(self, scene: Scene) -> AnalysisResult:
        leaves = scene.plant_mask.copy()
        for prompt in self.exclude:
            leaves &= ~scene.mask_of(prompt)
        bgr = scene.balanced[scene.coloured(leaves)]
        if len(bgr) == 0:
            return self.unmeasured("No leaves found in the photo.")

        lab = cv2.cvtColor(
            bgr.reshape(-1, 1, 3).astype(np.float32) / 255, cv2.COLOR_BGR2LAB
        ).reshape(-1, 3)
        hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
        # % 360 again: a hue just under 0° wraps to 360.0 in float32
        band = (hue // HUE_STEP).astype(int) * HUE_STEP % 360

        metrics: dict[str, float | None] = {}
        swatches = {}
        for start in BANDS:
            inside = band == start
            share = float(inside.mean() * 100)
            metrics[_key(start)] = round(share, 1)
            if inside.any():
                swatches[_key(start)] = _swatch(bgr[inside])
        return AnalysisResult(version=self.version, metrics=metrics, swatches=swatches)


def _swatch(bgr: np.ndarray) -> Swatch:
    """The mean colour of some pixels (BGR rows), with its name."""
    mean = bgr.mean(axis=0)
    lightness, a, b = cv2.cvtColor(
        mean.reshape(1, 1, 3).astype(np.float32) / 255, cv2.COLOR_BGR2LAB
    )[0, 0]
    blue, green, red = (round(float(v)) for v in mean)
    return Swatch(
        colour=f"#{red:02x}{green:02x}{blue:02x}",
        name=colour_name(
            float(lightness),
            float(np.hypot(a, b)),
            float(np.degrees(np.arctan2(b, a)) % 360),
        ),
    )
