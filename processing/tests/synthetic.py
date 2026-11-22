"""Synthetic photos for testing analyses without SAM 3 or real images."""

import cv2
import numpy as np

from aerobloom_processing.calibration import DICTIONARY
from aerobloom_processing.scene import Scene
from aerobloom_processing.segment import Detection

# BGR colours of things in the synthetic photos
GREEN_LEAF = (40, 160, 60)
YELLOW_LEAF = (40, 200, 220)
RED_FRUIT = (30, 30, 200)
GREEN_FRUIT = (60, 190, 120)
YELLOW_FRUIT = (20, 210, 230)  # a ripe yellow pepper
WHITE_FRUIT = (215, 220, 235)  # an unripe strawberry, too pale to have a hue
GLARE = (255, 255, 255)
BACKGROUND = (120, 120, 120)
# White paper as a camera exposes it: bright, but short of clipping
PAPER_WHITE = 210


def tag(side_px: int, white: int = PAPER_WHITE) -> np.ndarray:
    """An AprilTag whose black square is `side_px` wide, with its white margin, in BGR."""
    dictionary = cv2.aruco.getPredefinedDictionary(DICTIONARY)
    square = cv2.aruco.generateImageMarker(dictionary, 20, side_px)
    cell = side_px // 8
    square = cv2.copyMakeBorder(
        square, cell, cell, cell, cell, cv2.BORDER_CONSTANT, value=255
    )
    square = (square.astype(np.float64) * white / 255).astype(np.uint8)
    return cv2.cvtColor(square, cv2.COLOR_GRAY2BGR)


def place(image: np.ndarray, patch: np.ndarray, x: int, y: int) -> None:
    image[y : y + patch.shape[0], x : x + patch.shape[1]] = patch


def rectangle(
    shape: tuple[int, ...], x: int, y: int, width: int, height: int
) -> np.ndarray:
    mask = np.zeros(shape[:2], dtype=bool)
    mask[y : y + height, x : x + width] = True
    return mask


class FakeSegmenter:
    """Stands in for SAM 3: returns the masks it was given for each prompt."""

    def __init__(self, found: dict[str, list[np.ndarray]]):
        self.found = found
        self.calls: list[str] = []

    def __call__(self, image: np.ndarray, prompt: str) -> list[Detection]:
        self.calls.append(prompt)
        return [Detection(mask, 0.9) for mask in self.found.get(prompt, [])]


def blank() -> np.ndarray:
    return np.full((400, 600, 3), BACKGROUND, dtype=np.uint8)


def scene(image: np.ndarray, found: dict[str, list[np.ndarray]]) -> Scene:
    return Scene(image, "plant", FakeSegmenter(found))


def growing(image: np.ndarray, found: dict[str, list[np.ndarray]]) -> Scene:
    """A scene where everything `found` is on a plant filling the photo, for analyses that
    only count what's on a plant, such as fruit."""
    return scene(image, {"plant": [np.ones(image.shape[:2], dtype=bool)], **found})
