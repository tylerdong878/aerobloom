"""On-screen text and minimap, drawn over either renderer's frame. Frames are RGB."""
import math

import cv2

from . import world

FOOTPRINTS = world.footprints()


def _text(img, t, org, color=(255, 255, 255), scale=0.6, thick=1):
    k = img.shape[0] / 720
    scale, thick = scale * k, max(1, round(thick * k))
    org = (int(org[0] * k), int(org[1] * k))
    cv2.putText(img, t, (org[0] + 1, org[1] + 1), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, t, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


def draw(img, s, label):
    _minimap(img, s)
    k = img.shape[0] / 720
    h, w = int(img.shape[0] / k), int(img.shape[1] / k)  # layout in 720p units
    lines = [
        label,
        f"{'FLYING' if s['flying'] else 'LANDED'}   alt {s['z']:.1f} m   speed {s.get('speed', 0):.1f} m/s"
        f"   heading {s['heading']:.0f}   fov {s.get('fov', 70):.0f}",
        f"pos x {s['x']:+.1f}  y {s['y']:+.1f}   rc {s['rc']}",
    ]
    for i, t in enumerate(lines):
        _text(img, t, (10, h - 70 + i * 25))
    if s.get("bump"):
        _text(img, "BUMP", (w // 2 - 45, h // 2 - 80), (255, 70, 60), 1.1, 3)
    if s.get("battery", 100) < 20 and int(s["t"] * 2) % 2 == 0:
        _text(img, f"LOW BATTERY {s['battery']:.0f}%", (w // 2 - 130, 40), (255, 80, 60), 0.9, 2)


def _minimap(img, s):
    k = img.shape[0] / 720
    size, scale = int(200 * k), 7 * k
    ox, oy = img.shape[1] - size - int(10 * k), int(10 * k)
    mm = img[oy:oy + size, ox:ox + size]
    mm >>= 2
    c = size // 2
    to_px = lambda px, py: (int(c + px * scale), int(c - py * scale))
    for (x0, y0), (x1, y1) in world.PATHS:
        cv2.line(mm, to_px(x0, y0), to_px(x1, y1), (150, 125, 95), max(1, int(4 * k)))
    for shape, x, y, sx, sy, color in FOOTPRINTS:
        if shape in ("cyl", "sphere"):
            cv2.circle(mm, to_px(x, y), max(1, int(sx / 2 * scale)), color, -1, cv2.LINE_AA)
        else:
            cv2.rectangle(mm, to_px(x - sx / 2, y + sy / 2), to_px(x + sx / 2, y - sy / 2), color, -1)
    for a, b in zip(s["trail"], s["trail"][1:]):
        cv2.line(mm, to_px(*a), to_px(*b), (255, 150, 0), max(1, int(k)))
    h = math.radians(s["heading"])
    tip = to_px(s["x"] + math.sin(h) * 1.0, s["y"] + math.cos(h) * 1.0)
    cv2.arrowedLine(mm, to_px(s["x"], s["y"]), tip, (0, 255, 0) if s["flying"] else (200, 200, 200),
                    max(2, int(2 * k)), tipLength=0.5)
    cv2.rectangle(img, (ox, oy), (ox + size, oy + size), (255, 255, 255), 1)
