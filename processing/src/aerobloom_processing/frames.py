"""Turn photos, videos and folders of them into the frames worth analysing."""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".m4v"}


@dataclass
class Frame:
    source: Path
    image: np.ndarray  # BGR
    time_s: float | None  # position in the video, None for photos
    sharpness: float


def sharpness(bgr):
    """Variance of the Laplacian on a 480 px wide grey copy; low means blurry."""
    h, w = bgr.shape[:2]
    small = cv2.resize(bgr, (480, max(1, h * 480 // w)), interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())


def _thumb(bgr):
    return cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (64, 48), interpolation=cv2.INTER_AREA).astype(np.float32)


def expand(paths):
    """Files to process, in a stable order; folders are searched recursively."""
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += sorted(f for f in p.rglob("*") if f.suffix.lower() in IMAGE_EXTS | VIDEO_EXTS)
        elif p.suffix.lower() in IMAGE_EXTS | VIDEO_EXTS:
            out.append(p)
        else:
            raise ValueError(f"not an image, video or folder: {p}")
    return out


def video_frames(path, interval=1.0, min_sharpness=20.0, dedupe=4.0):
    """The sharpest frame from each `interval` seconds of video.

    Frames below `min_sharpness` are dropped (motion blur from the drone moving), and so
    are frames that barely differ from the last one kept (mean grey difference on a tiny
    thumbnail under `dedupe`), which happens a lot while hovering.
    """
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"can't open video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    window = max(1, round(interval * fps))
    last_thumb = None
    best, index = None, 0
    try:
        while True:
            ok, img = cap.read()
            if ok:
                s = sharpness(img)
                if best is None or s > best[1]:
                    best = (img, s, index)
                index += 1
            if best is not None and (not ok or index % window == 0):
                img_b, s_b, i_b = best
                best = None
                if s_b >= min_sharpness:
                    thumb = _thumb(img_b)
                    if last_thumb is None or np.abs(thumb - last_thumb).mean() >= dedupe:
                        last_thumb = thumb
                        yield Frame(Path(path), img_b, i_b / fps, s_b)
            if not ok:
                break
    finally:
        cap.release()


def frames(paths, interval=1.0, min_sharpness=20.0, dedupe=4.0):
    for p in expand(paths):
        if p.suffix.lower() in VIDEO_EXTS:
            yield from video_frames(p, interval, min_sharpness, dedupe)
        else:
            img = cv2.imread(str(p))
            if img is None:
                raise ValueError(f"can't read image: {p}")
            yield Frame(p, img, None, sharpness(img))
