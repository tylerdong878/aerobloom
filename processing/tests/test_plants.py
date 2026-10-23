import cv2
import numpy as np

from aerobloom_processing import plants

SOIL = (40, 70, 110)  # BGR brown
LEAF = (50, 160, 60)
YELLOW_LEAF = (40, 200, 220)


def scene(*discs, size=(480, 640)):
    img = np.full((*size, 3), SOIL, np.uint8)
    img = cv2.add(img, np.random.default_rng(0).integers(0, 12, img.shape, dtype=np.uint8))
    for (x, y, r, colour) in discs:
        cv2.circle(img, (x, y), r, colour, -1)
    return img


def test_bare_soil_has_no_plants():
    a = plants.analyse(scene())
    assert a.plants == [] and a.score is None and a.cover == 0


def test_green_plant_is_healthy():
    a = plants.analyse(scene((320, 240, 80, LEAF)))
    assert len(a.plants) == 1
    p = a.plants[0]
    assert p.label == "healthy" and p.score > 95
    assert 0.05 < a.cover < 0.08  # disc is ~6.5% of the frame


def test_yellowing_plant_scores_lower():
    img = scene((320, 240, 80, LEAF))
    cv2.ellipse(img, (320, 240), (80, 80), 0, 0, 180, YELLOW_LEAF, -1)  # bottom half yellow
    p = plants.analyse(img).plants[0]
    assert p.label == "stressed"
    assert 0.4 < p.yellow_frac < 0.6


def test_separate_plants_are_counted():
    a = plants.analyse(scene((150, 240, 60, LEAF), (480, 240, 60, LEAF)))
    assert len(a.plants) == 2


def test_tiny_specks_are_ignored():
    assert plants.analyse(scene((320, 240, 5, LEAF))).plants == []


def test_yellow_object_alone_is_not_a_plant():
    assert plants.analyse(scene((320, 240, 80, YELLOW_LEAF))).plants == []


def test_white_balance_recovers_green_under_warm_light():
    img = scene((320, 240, 80, LEAF)).astype(np.float32)
    img *= np.array([0.6, 0.9, 1.4])  # warm cast: less blue, more red
    warm = np.clip(img, 0, 255).astype(np.uint8)
    a = plants.analyse(warm, plants.Settings(white_balance=True))
    assert len(a.plants) == 1 and a.plants[0].label == "healthy"


def test_lawn_is_ground_cover_not_a_plant():
    img = np.full((480, 640, 3), LEAF, np.uint8)
    cv2.rectangle(img, (0, 0), (640, 120), (200, 180, 150), -1)  # sky
    a = plants.analyse(img)
    assert a.plants == [] and a.ground_cover > 0.5


def test_close_up_counts_with_higher_max_area():
    img = scene((320, 240, 220, LEAF))
    assert plants.analyse(img).plants == []
    assert len(plants.analyse(img, plants.Settings(max_plant_area=0.9)).plants) == 1


def test_yellow_path_next_to_plant_is_not_yellowing():
    img = scene((200, 240, 70, LEAF))
    cv2.rectangle(img, (275, 0), (330, 480), YELLOW_LEAF, -1)  # sand path beside the plant
    p = plants.analyse(img).plants[0]
    assert p.label == "healthy" and p.yellow_frac < 0.15


def leafy(img, cx, cy, r, colour=LEAF, n=60):
    rng = np.random.default_rng(1)
    for _ in range(n):
        a, d = rng.uniform(0, 2 * np.pi), r * np.sqrt(rng.uniform())
        cv2.ellipse(img, (int(cx + d * np.cos(a)), int(cy + d * np.sin(a))), (9, 4), float(np.degrees(a)), 0, 360, colour, -1)


def test_plant_touching_lawn_is_still_found():
    img = scene()
    cv2.rectangle(img, (0, 300), (640, 480), (60, 150, 70), -1)  # lawn along the bottom
    leafy(img, 320, 250, 60)  # crop whose lower leaves overlap the grass
    a = plants.analyse(img)
    assert a.ground_cover > 0.25
    assert len(a.plants) == 1 and a.plants[0].label == "healthy"
