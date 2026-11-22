"""Helpers for boolean masks: combining them, locating them, and tracing their outlines."""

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


type Box = tuple[int, int, int, int]  # left, top, right, bottom, in pixels, inclusive


def bounding_box(mask: np.ndarray) -> Box | None:
    """The smallest box around the mask, or None for an empty one."""
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def centre(mask: np.ndarray) -> tuple[float, float] | None:
    """The mask's centre of mass (x, y), or None for an empty one."""
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        return None
    return float(xs.mean()), float(ys.mean())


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
