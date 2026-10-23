"""Find plants in an RGB frame and score how healthy their foliage looks.

The Tello only has a colour camera, so there's no NIR for NDVI. This uses RGB
vegetation indices and leaf colour instead: green foliage is healthy, yellowing
(chlorosis) is an early sign of water, nitrogen or light stress, and brown is dead
or dying tissue. Brown is reported but doesn't affect the score, since colour alone
can't tell a dead leaf from the soil showing between leaves. It's a heuristic
baseline, not a trained model.
"""
from dataclasses import dataclass, field

import cv2
import numpy as np

# OpenCV hue is 0-180
GREEN_HUE = (34, 95)
# chlorotic leaves sit around 25-34; sand, straw and paths are below 23
YELLOW_HUE = (23, 34)
BROWN_HUE = (4, 23)
YELLOW_WEIGHT = 1.5
HEALTHY, WATCH = 80, 60


@dataclass
class Settings:
    min_plant_area: float = 0.002  # fraction of the frame
    # bigger green regions are lawn or dense canopy, reported as ground cover instead of a plant;
    # raise it for close-ups where one plant fills the frame
    max_plant_area: float = 0.3
    white_balance: bool = False
    exg_threshold: float = 0.05


@dataclass
class Plant:
    bbox: tuple  # x, y, w, h
    contour: np.ndarray = field(repr=False)
    area_frac: float
    green_frac: float
    yellow_frac: float
    brown_frac: float
    exg: float
    vari: float
    score: float
    label: str

    def to_dict(self):
        d = {k: getattr(self, k) for k in ("area_frac", "green_frac", "yellow_frac", "brown_frac", "exg", "vari",
                                         "score", "label")}
        d["bbox"] = [int(v) for v in self.bbox]
        d = {k: round(v, 4) if isinstance(v, float) else v for k, v in d.items()}
        d["score"] = round(self.score, 1)
        return d


@dataclass
class Analysis:
    plants: list
    cover: float  # fraction of the frame that's plant
    ground_cover: float  # fraction that's lawn-sized green, not counted as plants
    score: float | None  # area-weighted mean over plants
    label: str | None
    masks: dict = field(repr=False)  # green, yellow, brown, plant (bool arrays)


def label_for(score):
    return "healthy" if score >= HEALTHY else "watch" if score >= WATCH else "stressed"


def gray_world(bgr):
    """Simple white balance: scale channels so the frame averages to grey. Helps under warm indoor light."""
    f = bgr.astype(np.float32)
    means = f.reshape(-1, 3).mean(0)
    f *= means.mean() / np.maximum(means, 1)
    return np.clip(f, 0, 255).astype(np.uint8)


def indices(bgr):
    """Per-pixel excess green (ExG) and VARI. Both are higher for greener vegetation."""
    b, g, r = (c.astype(np.float32) for c in cv2.split(bgr))
    total = r + g + b + 1e-6
    exg = (2 * g - r - b) / total
    denom = g + r - b
    vari = np.where(np.abs(denom) > 1, (g - r) / np.where(np.abs(denom) > 1, denom, 1), 0)
    return exg, np.clip(vari, -1, 1)


def colour_masks(bgr, exg, settings):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    lit = v > 35
    green = (h >= GREEN_HUE[0]) & (h <= GREEN_HUE[1]) & (s > 40) & lit & (exg > settings.exg_threshold)
    yellow = (h >= YELLOW_HUE[0]) & (h < YELLOW_HUE[1]) & (s > 80) & (v > 90)
    brown = (h >= BROWN_HUE[0]) & (h < BROWN_HUE[1]) & (s > 60) & lit & (v < 170)
    return green, yellow, brown


def leaf_yellow(yellow, green, k, min_green_edge=0.2):
    """Yellow patches that are part of a plant: a good share of their edge borders green leaf.

    A yellowing leaf is mostly surrounded by green; a sand path or yellow object that
    the outline closing pulls in next to a plant only touches it along a sliver.
    """
    n, labels, stats, _ = cv2.connectedComponentsWithStats(yellow.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    h, w = yellow.shape
    for i in range(1, n):
        x, y, bw, bh, _ = stats[i]
        x0, y0, x1, y1 = max(0, x - k), max(0, y - k), min(w, x + bw + k), min(h, y + bh + k)
        comp = (labels[y0:y1, x0:x1] == i).astype(np.uint8)
        ring = cv2.dilate(comp, np.ones((3, 3), np.uint8), iterations=max(1, k // 2)).astype(bool) & ~comp.astype(bool)
        keep[i] = ring.any() and green[y0:y1, x0:x1][ring].mean() >= min_green_edge
    return keep[labels]


def lawn(green, k, max_area):
    """Lawn and other large solid green areas, as a bool mask.

    Opening with a big kernel keeps only green areas wide enough to hold it, so leaves
    and stems of crops that touch the grass in the image fall away and stay separate.
    """
    h, w = green.shape
    solid = cv2.morphologyEx(green.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    big = max(5, round(min(h, w) * 0.08)) | 1
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (big, big)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] > max_area * h * w
    # grow back over the grass fringe the opening shaved off
    return cv2.dilate(keep[labels].astype(np.uint8), np.ones((k, k), np.uint8)).astype(bool)


def analyse(bgr, settings=None):
    settings = settings or Settings()
    if settings.white_balance:
        bgr = gray_world(bgr)
    h, w = bgr.shape[:2]
    exg, vari = indices(bgr)
    green, yellow, brown = colour_masks(bgr, exg, settings)

    k = max(3, round(min(h, w) * 0.012)) | 1
    yellow = leaf_yellow(yellow, green, k)
    ground = lawn(green, k, settings.max_plant_area)

    # a plant's outline: green and yellow leaves, closed so gaps between leaves join up
    leaves = ((green | yellow) & ~ground).astype(np.uint8)
    leaves = cv2.morphologyEx(leaves, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    closed = cv2.morphologyEx(leaves, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k * 3, k * 3)))
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    plant_mask = np.zeros((h, w), np.uint8)
    ground = ground.astype(np.uint8)
    plants = []
    for c in contours:
        if cv2.contourArea(c) < settings.min_plant_area * h * w:
            continue
        m = np.zeros((h, w), np.uint8)
        cv2.drawContours(m, [c], -1, 1, -1)
        inside = m.astype(bool)
        if inside.mean() > settings.max_plant_area:
            ground |= m
            continue
        # a yellow pixel only counts if the plant has real green in it; a yellow object alone isn't a plant
        g, y, b = (int((mask & inside).sum()) for mask in (green, yellow, brown & ~green & ~yellow))
        if g < 0.15 * inside.sum():
            continue
        plant_mask |= m
        foliage = g + y + b
        leaf = (green | yellow) & inside
        score = 100.0 * g / (g + YELLOW_WEIGHT * y)
        plants.append(Plant(
            bbox=cv2.boundingRect(c), contour=c, area_frac=float(inside.sum() / (h * w)),
            green_frac=g / foliage, yellow_frac=y / foliage, brown_frac=b / foliage,
            exg=float(exg[leaf].mean()), vari=float(vari[leaf].mean()),
            score=float(score), label=label_for(score)))

    plants.sort(key=lambda p: -p.area_frac)
    total = sum(p.area_frac for p in plants)
    score = sum(p.score * p.area_frac for p in plants) / total if plants else None
    pm = plant_mask.astype(bool)
    return Analysis(plants, float(pm.mean()), float((ground.astype(bool) & green).mean()), score,
                    label_for(score) if score is not None else None,
                    {"green": green & pm, "yellow": yellow & pm, "brown": brown & pm & ~green & ~yellow, "plant": pm,
                     "ground": ground.astype(bool)})
