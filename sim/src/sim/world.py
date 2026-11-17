"""The sim world: a small garden. Shared by both renderers and the minimap.

Each part is (shape, (x, y, z_base), (size_x, size_y, size_z), (r, g, b), yaw_deg, material, pitch_deg).
Shapes fill the box [-sx/2, sx/2] x [-sy/2, sy/2] x [z_base, z_base + sz]:
box, cyl (cylinder), sphere, berry (low-poly sphere), cone, wedge (roof prism, ridge along x).
blade is a leaf: base at pos, pointing along yaw, tilted up by pitch, sized (width, length, length).
Materials (GPU renderer): default, wood, soil, leaf, bark, plastic, metal, paint, roof, blade, petal.
GROUPS[i] is (kind, bed, root) for PARTS[i]: what the seasons change (see KINDS) and, for the
bed plants, which BEDS entry they grow in (else -1) and where the plant's root is (else None).
"""
import math
import random
from contextlib import contextmanager

WOOD = (150, 105, 65)
SOIL = (70, 50, 36)
LEAVES = [(62, 128, 52), (84, 150, 62), (54, 112, 44), (98, 146, 58)]
FLOWERS = [(225, 60, 85), (245, 205, 60), (175, 95, 210), (250, 250, 250), (250, 140, 60)]

PARTS = []
GROUPS = []
KINDS = {"none": 0, "tree_leaf": 1, "canopy": 2, "grass": 3, "crop": 4, "flower": 5, "fruit": 6}
TREES = []  # (x, y, height)
_kind = ("none", -1, None)
PATHS = [((0.0, 0.5), (0.0, 7.2)), ((-2.4, 4.0), (1.2, 4.0)), ((0.0, 2.0), (4.5, -1.0))]

# AprilTag 36h11 as the drone's tag_detector reads it: the black square is TAG_SIZE across,
# 8x8 cells with a black outer ring; the 6x6 inner bits are row-major from the top, 1 = black
# (from OpenCV's DICT_APRILTAG_36h11)
TAG_SIZE = 0.15
TAG_BITS = {20: 0x0ad6da47e, 21: 0xd1a633e5e, 22: 0x805a754ce, 23: 0x14bcc7b06, 24: 0xc6ec2acba}
TAGS = {}  # id -> ((x, y, z) centre, facing deg: the face looks along (cos, sin), 0 = +x)
BEDS = []  # (x, y, width, depth, main crop) in build order


def _add(shape, pos, size, color, yaw=0.0, mat="default", pitch=0.0, kind=None):
    PARTS.append((shape, pos, size, color, yaw, mat, pitch))
    GROUPS.append((KINDS[kind or _kind[0]], _kind[1], _kind[2]))


@contextmanager
def _as(kind, bed=-1, root=None):
    global _kind
    saved, _kind = _kind, (kind, bed, root)
    try:
        yield
    finally:
        _kind = saved


def _shade(color, k):
    return tuple(max(0, min(255, int(c * k))) for c in color)


LETTUCE = (115, 170, 65)
TOMATO_LEAF = (60, 112, 45)
BASIL = (62, 128, 48)
GRASS = [(78, 120, 52), (92, 135, 58), (70, 108, 46), (104, 140, 64)]


def _leaf(pos, yaw, pitch, length, width, color, mat="blade"):
    _add("blade", pos, (width, length, length), color, yaw, mat, pitch,
         kind="flower" if mat == "petal" and _kind[0] == "crop" else None)


def _lettuce(x, y, z, rng):
    """Rosette of broad cupped leaves, lighter toward the center."""
    layers = [(10, 0.16, 0.13, 18, 0.88), (8, 0.13, 0.115, 40, 1.0), (6, 0.1, 0.09, 62, 1.12), (4, 0.07, 0.06, 80, 1.25)]
    for k, (n, length, width, pitch, light) in enumerate(layers):
        for i in range(n):
            yaw = i * 360 / n + k * 17 + rng.uniform(-8, 8)
            _leaf((x, y, z + 0.004 + k * 0.008), yaw, pitch + rng.uniform(-6, 6), length * rng.uniform(0.9, 1.1),
                  width * rng.uniform(0.9, 1.1), _shade(LETTUCE, light * rng.uniform(0.93, 1.07)))


def _tomato(x, y, z, rng):
    """Staked tomato: stem, drooping compound leaves, clusters of fruit."""
    _add("cyl", (x + 0.05, y, z), (0.018, 0.018, 0.78), (160, 130, 90), mat="wood", kind="none")
    _add("cyl", (x, y, z), (0.018, 0.018, 0.62), (80, 115, 50), mat="default")
    for k in range(6):
        hz = z + 0.08 + k * 0.09
        for j in range(2):
            yaw = k * 137 + j * 180 + rng.uniform(-20, 20)
            col = _shade(TOMATO_LEAF, rng.uniform(0.85, 1.15))
            a = math.radians(yaw)
            d = (-math.sin(a), math.cos(a))
            _leaf((x, y, hz), yaw, rng.uniform(-5, 25), 0.15, 0.07, col)
            for side in (-1, 1):
                _leaf((x + d[0] * 0.05, y + d[1] * 0.05, hz + 0.008), yaw + side * 65, rng.uniform(0, 20),
                      0.085, 0.045, col)
    for _ in range(rng.randint(2, 3)):
        cz, ca = z + rng.uniform(0.12, 0.42), rng.uniform(0, 6.283)
        cx, cy = x + 0.06 * math.cos(ca), y + 0.06 * math.sin(ca)
        ripe = rng.choice([(200, 35, 25), (205, 40, 28), (225, 110, 30), (115, 155, 55)])
        for _ in range(rng.randint(2, 3)):
            r = rng.uniform(0.045, 0.065)
            _add("berry", (cx + rng.uniform(-0.03, 0.03), cy + rng.uniform(-0.03, 0.03), cz + rng.uniform(-0.03, 0.03)),
                 (r, r, r * 0.9), ripe, mat="plastic", kind="fruit")


def _flower(x, y, z, rng):
    """A few stems with narrow leaves and a head of petals."""
    for i in range(4):
        _leaf((x, y, z + 0.003), i * 90 + rng.uniform(-20, 20), 20, 0.1, 0.05, _shade(LEAVES[1], rng.uniform(0.85, 1.1)))
    for _ in range(rng.randint(2, 3)):
        sx, sy, h = x + rng.uniform(-0.04, 0.04), y + rng.uniform(-0.04, 0.04), rng.uniform(0.22, 0.4)
        _add("cyl", (sx, sy, z), (0.008, 0.008, h), (75, 125, 50))
        for f in (0.3, 0.55):
            _leaf((sx, sy, z + h * f), rng.uniform(0, 360), 30, 0.08, 0.03, _shade(LEAVES[0], rng.uniform(0.9, 1.1)))
        color, n = rng.choice(FLOWERS), rng.randint(10, 14)
        for i in range(n):
            _leaf((sx, sy, z + h), i * 360 / n + rng.uniform(-5, 5), rng.uniform(5, 25), 0.05, 0.024,
                  _shade(color, rng.uniform(0.9, 1.05)), mat="petal")
        _add("berry", (sx, sy, z + h - 0.012), (0.03, 0.03, 0.022), rng.choice([(240, 190, 50), (110, 70, 35)]),
             kind="flower")


def _basil(x, y, z, rng):
    """Bushy herb: short stems with leaf pairs spiraling up."""
    for _ in range(rng.randint(3, 5)):
        sx, sy, h = x + rng.uniform(-0.05, 0.05), y + rng.uniform(-0.05, 0.05), rng.uniform(0.12, 0.22)
        _add("cyl", (sx, sy, z), (0.007, 0.007, h), (70, 115, 45))
        yaw0 = rng.uniform(0, 360)
        for k, hz in enumerate(range(3, int(h * 100), 4)):
            for side in (0, 180):
                _leaf((sx, sy, z + hz / 100), yaw0 + k * 90 + side, rng.uniform(25, 50), 0.06 - k * 0.004, 0.038,
                      _shade(BASIL, rng.uniform(0.85, 1.15)))
        for i in range(3):
            _leaf((sx, sy, z + h), yaw0 + i * 120, 70, 0.03, 0.02, _shade(BASIL, 1.2))


def _grass_tuft(x, y, rng, scale=1.0):
    color = rng.choice(GRASS)
    for _ in range(rng.randint(5, 8)):
        _add_grass((x + rng.uniform(-0.02, 0.02), y + rng.uniform(-0.02, 0.02), 0.0), rng.uniform(0, 360),
              rng.uniform(55, 85), rng.uniform(0.07, 0.15) * scale, rng.uniform(0.01, 0.016),
              _shade(color, rng.uniform(0.85, 1.15)))


def _add_grass(*args):
    with _as("grass"):
        _leaf(*args)


def _near_path(x, y, margin=0.45):
    for (x0, y0), (x1, y1) in PATHS:
        dx, dy = x1 - x0, y1 - y0
        t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
        if math.hypot(x - x0 - dx * t, y - y0 - dy * t) < margin:
            return True
    return False


def _bed(x, y, w, d, rng):
    """Raised wooden bed with soil and rows of plants."""
    _add("box", (x, y, 0.0), (w, d, 0.35), WOOD, mat="wood")
    _add("box", (x, y, 0.35), (w - 0.08, d - 0.08, 0.025), SOIL, mat="soil")
    kinds = [_lettuce, _tomato, _flower, _basil]
    kind = rng.choice(kinds)
    BEDS.append((x, y, w, d, kind.__name__.strip("_")))
    bed = len(BEDS) - 1
    nx, ny = max(1, int((w - 0.2) / 0.36)), max(1, int((d - 0.2) / 0.36))
    for i in range(nx):
        for j in range(ny):
            px = x - (nx - 1) * 0.18 + i * 0.36 + rng.uniform(-0.03, 0.03)
            py = y - (ny - 1) * 0.18 + j * 0.36 + rng.uniform(-0.03, 0.03)
            with _as("crop", bed, (px, py, 0.375)):
                (kind if rng.random() < 0.8 else rng.choice(kinds))(px, py, 0.375, rng)
    for _ in range(int((w + d) * 6)):
        side = rng.random()
        if side < 0.5:
            gx, gy = x + rng.uniform(-w / 2, w / 2), y + (d / 2 + 0.05) * (1 if side < 0.25 else -1)
        else:
            gx, gy = x + (w / 2 + 0.05) * (1 if side < 0.75 else -1), y + rng.uniform(-d / 2, d / 2)
        if not _near_path(gx, gy, 0.3):
            _grass_tuft(gx, gy, rng, 1.3)


def _tag(tid, x, y, z, facing):
    """A tag sign on a post, centred at (x, y, z), its face looking toward `facing` deg."""
    TAGS[tid] = ((x, y, z), facing)
    f = math.radians(facing)
    n, right = (math.cos(f), math.sin(f)), (-math.sin(f), math.cos(f))
    yaw = facing - 90  # box local +y onto the face normal
    board, cell = 0.24, TAG_SIZE / 8
    _add("cyl", (x - n[0] * 0.02, y - n[1] * 0.02, 0.0), (0.03, 0.03, z - board / 2), WOOD, mat="wood")
    _add("box", (x, y, z - board / 2), (board, 0.012, board), (240, 240, 240), yaw, mat="paint")
    bits = TAG_BITS[tid]
    for row in range(8):
        black = [row in (0, 7) or col in (0, 7) or bool(bits >> (35 - (row - 1) * 6 - (col - 1)) & 1)
                 for col in range(8)]
        col = 0
        while col < 8:
            if not black[col]:
                col += 1
                continue
            end = col
            while end + 1 < 8 and black[end + 1]:
                end += 1
            along, up = ((col + end) / 2 - 3.5) * cell, (3.5 - row) * cell
            _add("box", (x + right[0] * along + n[0] * 0.0075, y + right[1] * along + n[1] * 0.0075,
                         z + up - cell / 2), ((end - col + 1) * cell, 0.003, cell), (18, 18, 18), yaw, mat="paint")
            col = end + 1


def _tree(x, y, h, rng):
    TREES.append((x, y, h))
    _add("cone", (x, y, 0.0), (0.42, 0.42, h * 0.9), (105, 78, 55), mat="bark")
    _add("cyl", (x, y, 0.0), (0.26, 0.26, h), (105, 78, 55), mat="bark")
    for _ in range(7):
        s = rng.uniform(0.9, 1.5)
        cx, cy, cz = x + rng.uniform(-0.7, 0.7), y + rng.uniform(-0.7, 0.7), h - 0.5 + rng.uniform(-0.2, 0.7)
        color = _shade(rng.choice(LEAVES), rng.uniform(0.8, 1.05))
        _add("sphere", (cx, cy, cz), (s * 0.92, s * 0.92, s * 0.83), _shade(color, 0.8), mat="leaf", kind="canopy")
        r = s / 2
        for _ in range(130):
            dz = rng.uniform(-0.5, 1.0)
            a = rng.uniform(0, 6.283)
            ring = math.sqrt(max(0.0, 1 - dz * dz))
            dx, dy = ring * math.cos(a), ring * math.sin(a)
            with _as("tree_leaf"):
                _leaf((cx + dx * r, cy + dy * r, cz + r * 0.9 + dz * r * 0.9), math.degrees(math.atan2(-dx, dy)),
                      rng.uniform(-20, 50) + dz * 30, rng.uniform(0.12, 0.18), rng.uniform(0.07, 0.1),
                      _shade(color, rng.uniform(0.85, 1.2)))


def _branches(x, y, h, rng):
    """Limbs inside the canopy, for when the leaves are off. Thinner than a collider."""
    for i in range(6):
        yaw, pitch = i * 60 + rng.uniform(-20, 20), rng.uniform(35, 60)
        z, length = h * rng.uniform(0.55, 0.85), rng.uniform(0.6, 0.95)
        _add("cyl", (x, y, z), (0.045, 0.045, length), (95, 72, 52), yaw, "bark", pitch)
        a, p = math.radians(yaw), math.radians(pitch)
        end = (x + math.sin(p) * math.sin(a) * length * 0.8, y - math.sin(p) * math.cos(a) * length * 0.8,
               z + math.cos(p) * length * 0.8)
        for k in (-1, 1):
            _add("cyl", end, (0.022, 0.022, length * 0.5), (95, 72, 52), yaw + k * rng.uniform(25, 45), "bark",
                 pitch + rng.uniform(-15, 10))


def _build():
    rng = random.Random(4791)

    _add("cyl", (0.0, 0.0, 0.0), (0.9, 0.9, 0.012), (55, 57, 62), mat="plastic")
    for pos, size in (((-0.17, 0.0, 0.012), (0.06, 0.4, 0.003)), ((0.17, 0.0, 0.012), (0.06, 0.4, 0.003)),
                      ((0.0, 0.0, 0.012), (0.34, 0.06, 0.003))):
        _add("box", pos, size, (240, 240, 240), mat="paint")

    _bed(2.5, 3.0, 2.4, 1.0, rng)
    _bed(2.5, 5.0, 2.4, 1.0, rng)
    _bed(-3.0, 4.0, 1.0, 2.6, rng)
    _bed(-1.5, 8.4, 3.0, 1.0, rng)
    _bed(5.5, -1.5, 1.0, 2.0, rng)

    _add("box", (-6.0, -3.0, 0.0), (2.2, 1.8, 1.9), (196, 170, 140), mat="wood")
    _add("wedge", (-6.0, -3.0, 1.9), (2.5, 2.2, 0.7), (120, 60, 50), mat="roof")
    _add("box", (-6.4, -2.09, 0.0), (0.7, 0.04, 1.6), (120, 85, 60), mat="wood")
    _add("box", (-5.4, -2.09, 0.9), (0.55, 0.04, 0.45), (40, 55, 70), mat="plastic")

    _tree(7.0, 8.0, 2.6, rng)
    _tree(-7.5, 9.0, 3.0, rng)
    _tree(8.0, -6.0, 2.2, rng)
    _tree(-9.0, -7.5, 2.8, rng)

    # marker posts, handy targets for vision tests
    for (x, y), c in (((0.0, 11.0), (220, 50, 50)), ((-4.5, 0.5), (50, 110, 230)), ((4.0, 9.5), (240, 200, 40))):
        _add("cyl", (x, y, 0.0), (0.08, 0.08, 1.6), (200, 200, 205), mat="metal")
        _add("box", (x, y, 1.6), (0.35, 0.04, 0.35), c, mat="paint")

    _add("cyl", (4.5, 7.0, 0.0), (0.6, 0.6, 0.9), (50, 85, 140), mat="plastic")
    _add("cyl", (4.5, 7.0, 0.9), (0.62, 0.62, 0.03), (40, 70, 115), mat="plastic")
    _add("cyl", (1.4, 1.2, 0.0), (0.2, 0.2, 0.22), (70, 150, 90), mat="plastic")
    for i in range(-10, 11):
        _add("box", (i, 13.0, 0.0), (0.09, 0.09, 1.05), (205, 185, 150), mat="wood")
    for z in (0.35, 0.75):
        _add("box", (0.0, 13.0, z), (20.0, 0.04, 0.1), (205, 185, 150), mat="wood")

    for _ in range(140):
        _grass_tuft(rng.uniform(-10, 10), 13.0 + rng.uniform(-0.35, 0.25), rng, 1.8)
    for cx, cy, r in ((7.0, 8.0, 0.5), (-7.5, 9.0, 0.5), (8.0, -6.0, 0.5), (-9.0, -7.5, 0.5), (4.5, 7.0, 0.45),
                      (0.0, 11.0, 0.15), (-4.5, 0.5, 0.15), (4.0, 9.5, 0.15)):
        for _ in range(18):
            a, dist = rng.uniform(0, 6.283), r + rng.uniform(0.0, 0.25)
            _grass_tuft(cx + dist * math.cos(a), cy + dist * math.sin(a), rng, 1.4)
    for _ in range(40):
        gx, gy = -6.0 + rng.uniform(-1.25, 1.25), -3.0 + rng.choice([-1, 1]) * (0.95 + rng.uniform(0, 0.15))
        _grass_tuft(gx, gy, rng, 1.5)
    for _ in range(260):
        gx, gy = rng.uniform(-11, 11), rng.uniform(-10, 12.5)
        if not _near_path(gx, gy) and math.hypot(gx, gy) > 0.7:
            _grass_tuft(gx, gy, rng)

    # one tag per bed, at the front edge facing open ground (after the rng calls, so the
    # garden itself is unchanged)
    _tag(20, 2.5, 2.44, 0.55, -90)
    _tag(21, 2.5, 5.56, 0.55, 90)
    _tag(22, -2.44, 4.0, 0.55, 0)
    _tag(23, -1.5, 7.84, 0.55, -90)
    _tag(24, 4.94, -1.5, 0.55, 180)

    branch_rng = random.Random(77)
    for x, y, h in TREES:
        _branches(x, y, h, branch_rng)


_build()


def footprints():
    """Minimap shapes: (shape, x, y, sx, sy, color)."""
    return [(shape, x, y, sx, sy, color) for shape, (x, y, z), (sx, sy, _), color, *_ in PARTS
            if max(sx, sy) >= 0.5 and z < 1.0]


def colliders():
    """Solid boxes the drone can bump into: (x0, y0, z0, x1, y1, z1)."""
    out = []
    for shape, (x, y, z), (sx, sy, sz), _, yaw, *_ in PARTS:
        if shape in ("blade", "berry") or min(sx, sy) < 0.05 or sz < 0.05:
            continue
        hx, hy = (max(sx, sy) / 2,) * 2 if yaw % 180 else (sx / 2, sy / 2)
        out.append((x - hx, y - hy, z, x + hx, y + hy, z + sz))
    return out
