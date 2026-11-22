"""Helpers for boolean masks: combining them and tracing them as outlines."""

from collections.abc import Iterable

import cv2
import numpy as np

from .models import Outline

# How far, in pixels, a simplified outline may stray from the mask edge. Invisible on
# screen, and cuts the points sent per mask several-fold.
OUTLINE_TOLERANCE_PX = 1.5


def union(masks: Iterable[np.ndarray], shape: tuple[int, ...]) -> np.ndarray:
    """Every pixel in any of the masks, as one mask of `shape` (height, width)."""
    combined = np.zeros(shape[:2], dtype=bool)
    for mask in masks:
        combined |= mask
    return combined


def outline(mask: np.ndarray) -> Outline:
    """The mask's outer edges as simplified polygons, skipping specks too small to draw."""
    contours, _ = cv2.findContours(
        mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    polygons = (
        cv2.approxPolyDP(c, OUTLINE_TOLERANCE_PX, closed=True) for c in contours
    )
    return [
        [(int(x), int(y)) for x, y in polygon.reshape(-1, 2)]
        for polygon in polygons
        if len(polygon) >= 3
    ]
