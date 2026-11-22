"""Calibrate a photo against the AprilTag at the plant.

The drone lines up on the plant's tag before taking photos, so the tag is in view. Its
known size gives the photo a scale (millimetres per pixel), and the white margin printed
around it is a reference for correcting colours, so lighting doesn't shift them.
"""

from dataclasses import dataclass

import cv2
import numpy as np

# The tags' black square, as printed (tag_size in the drone's tag_detector)
TAG_SIDE_MM = 150.0
DICTIONARY = cv2.aruco.DICT_APRILTAG_36h11

# The tag drawn straight-on: an 8-cell black square inside a 1-cell white margin.
CELL_PX = 10
CANVAS_PX = 10 * CELL_PX
# Bands to sample, as distances from the centre, kept clear of the blurred edges
WHITE_BAND = (4.2 * CELL_PX, 4.8 * CELL_PX)  # middle of the white margin
BLACK_BAND = (3.2 * CELL_PX, 3.8 * CELL_PX)  # middle of the black border
# The margin only counts as white if it is clearly brighter than the border and close
# enough to grey that a colour cast, not the paper, explains the difference.
MIN_CONTRAST = 60
MAX_GAIN = 2.0
# A margin this bright in any channel is overexposed: the cast is clipped away there,
# so correcting by it would make colours worse, not better.
MAX_WHITE = 250


@dataclass(frozen=True)
class Calibration:
    mm_per_px: float
    # Per BGR channel, to turn the tag's margin neutral grey; None if it isn't usable
    white_gains: np.ndarray | None

    def balance(self, image: np.ndarray) -> np.ndarray:
        """The image with its colour cast removed, or as it was without a white reference."""
        if self.white_gains is None:
            return image
        return np.clip(image * self.white_gains, 0, 255).astype(np.uint8)


_detector = cv2.aruco.ArucoDetector(
    cv2.aruco.getPredefinedDictionary(DICTIONARY), cv2.aruco.DetectorParameters()
)


def calibrate(image: np.ndarray) -> Calibration | None:
    """Calibration from the largest (nearest) tag in a BGR image, or None if none is seen."""
    corners = _largest_tag(image)
    if corners is None:
        return None
    sides = np.linalg.norm(corners - np.roll(corners, 1, axis=0), axis=1)
    return Calibration(
        mm_per_px=TAG_SIDE_MM / float(sides.mean()),
        white_gains=_white_gains(image, corners),
    )


def _largest_tag(image: np.ndarray) -> np.ndarray | None:
    """The four corners of the biggest tag in view, clockwise from top-left."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found, ids, _ = _detector.detectMarkers(gray)
    if ids is None:
        return None
    return max((c.reshape(4, 2) for c in found), key=cv2.contourArea)


def _white_gains(image: np.ndarray, corners: np.ndarray) -> np.ndarray | None:
    """Per-channel gains that make the tag's white margin grey, keeping its brightness."""
    straight = _straighten(image, corners)
    white = _band(straight, WHITE_BAND).mean(axis=0)
    black = _band(straight, BLACK_BAND).mean(axis=0)
    if white.mean() - black.mean() < MIN_CONTRAST:
        return None  # covered, in shadow, or printed without a margin
    if white.max() >= MAX_WHITE:
        return None  # overexposed
    gains = white.mean() / np.maximum(white, 1.0)
    if gains.max() > MAX_GAIN or gains.min() < 1 / MAX_GAIN:
        return None  # too strong a cast to be lighting; probably not a white margin
    return gains


def _straighten(image: np.ndarray, corners: np.ndarray) -> np.ndarray:
    """The tag and its margin warped to a square canvas, as if seen straight-on."""
    black = np.array(
        [
            [CELL_PX, CELL_PX],
            [9 * CELL_PX, CELL_PX],
            [9 * CELL_PX, 9 * CELL_PX],
            [CELL_PX, 9 * CELL_PX],
        ],
        dtype=np.float32,
    )
    warp = cv2.getPerspectiveTransform(corners.astype(np.float32), black)
    return cv2.warpPerspective(image, warp, (CANVAS_PX, CANVAS_PX))


def _band(square: np.ndarray, band: tuple[float, float]) -> np.ndarray:
    """Pixels of the straightened tag in a square ring between two distances from its centre."""
    centre = (CANVAS_PX - 1) / 2
    ys, xs = np.indices(square.shape[:2])
    distance = np.maximum(abs(xs - centre), abs(ys - centre))
    return square[(distance >= band[0]) & (distance <= band[1])].astype(np.float64)
