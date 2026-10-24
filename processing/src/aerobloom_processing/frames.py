"""Load photos and videos as frames to analyse."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .models import FrameMeta

IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"})
VIDEO_SUFFIXES = frozenset({".mp4", ".mov", ".avi", ".mkv", ".m4v"})


@dataclass(frozen=True)
class Frame:
    image: np.ndarray  # BGR, as OpenCV loads it
    meta: FrameMeta


def load(paths: Iterable[Path], interval_s: float = 1.0) -> Iterator[Frame]:
    """Frames from photos, videos and folders of them, taking one every `interval_s` of video."""
    for path in expand(paths):
        if path.suffix.lower() in VIDEO_SUFFIXES:
            yield from read_video(path, interval_s)
        else:
            yield read_image(path)


def expand(paths: Iterable[Path]) -> list[Path]:
    """Media files to process, in a stable order. Folders are searched recursively."""
    files = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob("*") if _is_media(p)))
        elif _is_media(path):
            files.append(path)
        else:
            raise ValueError(f"not an image, video or folder: {path}")
    return files


def read_image(path: Path) -> Frame:
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"can't read image: {path}")
    return Frame(image, FrameMeta(source=str(path)))


def decode_image(data: bytes, source: str) -> Frame:
    """A frame from encoded image bytes, such as an uploaded JPEG."""
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"can't decode image: {source}")
    return Frame(image, FrameMeta(source=source))


def read_video(path: Path, interval_s: float) -> Iterator[Frame]:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError(f"can't open video: {path}")
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    step = max(1, round(interval_s * fps))
    try:
        index = 0
        while True:
            ok, image = capture.read()
            if not ok:
                break
            if index % step == 0:
                yield Frame(image, FrameMeta(source=str(path), time_s=index / fps))
            index += 1
    finally:
        capture.release()


def _is_media(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_SUFFIXES | VIDEO_SUFFIXES
