"""Basic renderer: flat-shaded polygons drawn with OpenCV, no GPU needed.

Fallback for when render_gl can't get an OpenGL context. Only draws box parts, and of the
garden's sky and season only daylight, clouds and snow on the ground.
"""
import math
from datetime import datetime

import cv2
import numpy as np

from . import seasons, world


def _sky(env):
    """(daylight 0..1, overcast 0..1, snow 0..1) from the garden's state, or a clear day."""
    if not env or "sim_time" not in env:
        return 1.0, 0.0, 0.0
    el, _ = seasons.sun_position(datetime.fromisoformat(env["sim_time"]))
    day = min(1.0, max(0.0, (el + 6) / 12))
    return 0.08 + 0.92 * day, float(env.get("cloud_cover", 0)), min(1.0, env.get("snow_cm", 0) / 4)

FOV = 70     # deg, horizontal
NEAR = 0.05  # m
GRID = 10    # grid spans -GRID..GRID m
LIGHT = np.array([0.4, -0.5, 0.75]) / np.linalg.norm([0.4, -0.5, 0.75])


def _box_faces(cx, cy, z0, w, d, h, yaw=0.0):
    """Faces of a box as (4 corner points, outward normal)."""
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    rot = lambda x, y: (cx + x * c - y * s, cy + x * s + y * c)
    x0, x1, y0, y1, z1 = -w / 2, w / 2, -d / 2, d / 2, z0 + h
    faces = [
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1)),
        ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0)),
        ([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], (0, 1, 0)),
        ([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], (-1, 0, 0)),
        ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0)),
    ]
    out = []
    for pts, (nx, ny, nz) in faces:
        out.append(([(*rot(x, y), z) for x, y, z in pts], (nx * c - ny * s, nx * s + ny * c, nz)))
    return out


def _shade(color, normal):
    k = 0.45 + 0.55 * max(0.0, float(np.dot(normal, LIGHT)))
    return tuple(int(c * k) for c in color)


class _Camera:
    def __init__(self, pos, target, w, h, fov=FOV, up=(0, 0, 1)):
        self.w, self.h = w, h
        self.pos = np.asarray(pos, float)
        f = np.asarray(target, float) - self.pos
        self.f = f / np.linalg.norm(f)
        r = np.cross(self.f, up)
        self.r = r / np.linalg.norm(r)
        self.u = np.cross(self.r, self.f)
        self.focal = (w / 2) / math.tan(math.radians(fov / 2))

    def to_cam(self, pts):
        d = np.asarray(pts, float) - self.pos
        return np.stack([d @ self.r, d @ self.u, d @ self.f], axis=-1)

    def project(self, cam_pts):
        return [(int(self.w / 2 + self.focal * x / z), int(self.h / 2 - self.focal * y / z)) for x, y, z in cam_pts]

    def clip(self, cam_pts):
        """Clip a polygon against the near plane (Sutherland-Hodgman)."""
        out = []
        for i in range(len(cam_pts)):
            a, b = cam_pts[i], cam_pts[(i + 1) % len(cam_pts)]
            if a[2] >= NEAR:
                out.append(a)
            if (a[2] >= NEAR) != (b[2] >= NEAR):
                out.append(a + (b - a) * ((NEAR - a[2]) / (b[2] - a[2])))
        return out

    def line(self, img, p, q, color, thickness=1):
        a, b = self.to_cam([p, q])
        if a[2] < NEAR and b[2] < NEAR:
            return
        if a[2] < NEAR:
            a = a + (b - a) * ((NEAR - a[2]) / (b[2] - a[2]))
        elif b[2] < NEAR:
            b = b + (a - b) * ((NEAR - b[2]) / (a[2] - b[2]))
        p2, q2 = self.project([a, b])
        cv2.line(img, p2, q2, color, thickness, cv2.LINE_AA)


class CVRenderer:
    name = "basic"

    def __init__(self, width, height):
        self.w, self.h = width, height
        self.world = []  # (points, normal, color)
        for shape, (x, y, z0), (sx, sy, sz), color, yaw, *_ in world.PARTS:
            if shape == "box":
                for pts, n in _box_faces(x, y, z0, sx, sy, sz, yaw):
                    self.world.append((pts, n, color))

    def render(self, s, fpv=False):
        x, y, z, hdg, flying, trail = s["x"], s["y"], s["z"], s["heading"], s["flying"], s["trail"]
        h = math.radians(hdg)
        fwd = np.array([math.sin(h), math.cos(h), 0.0])
        right = np.array([math.cos(h), -math.sin(h), 0.0])
        drone = np.array([x, y, z])

        if s.get("down"):
            eye = drone + (0, 0, 0.06)
            cam = _Camera(eye, eye - (0, 0, 1), self.w, self.h, s.get("fov", FOV), up=fwd)
            fpv = True
        elif fpv:
            eye = drone + fwd * 0.1 + (0, 0, 0.02)
            cam = _Camera(eye, eye + fwd, self.w, self.h, s.get("fov", FOV))
        else:
            eye = drone - fwd * 2.5 + (0, 0, 1.2)
            eye[2] = max(eye[2], 0.4)
            cam = _Camera(eye, drone + fwd * 1.0, self.w, self.h, s.get("fov", FOV))

        light, cloud, snow = _sky(s.get("env"))
        img = np.empty((self.h, self.w, 3), np.uint8)
        t = np.linspace(0, 1, self.h)[:, None]
        top = np.array([120, 170, 230]) * (1 - cloud) + np.array([170, 175, 182]) * cloud
        bottom = np.array([200, 225, 250]) * (1 - cloud) + np.array([200, 202, 206]) * cloud
        img[:] = ((top * (1 - t) + bottom * t) * light)[:, None, :].astype(np.uint8)
        ground = np.array([70, 120, 70]) * (1 - snow) + np.array([225, 228, 235]) * snow
        self._poly(img, cam, [(-60, -60, 0), (60, -60, 0), (60, 60, 0), (-60, 60, 0)],
                   tuple(int(v * light) for v in ground))

        for i in range(-GRID, GRID + 1):
            c = (110, 150, 110) if i else (160, 200, 160)
            cam.line(img, (i, -GRID, 0), (i, GRID, 0), c)
            cam.line(img, (-GRID, i, 0), (GRID, i, 0), c)

        self._poly(img, cam, [(-0.4, -0.4, 0.001), (0.4, -0.4, 0.001), (0.4, 0.4, 0.001), (-0.4, 0.4, 0.001)], (230, 230, 230))
        r = 0.25
        shadow = [(x + r * math.cos(a), y + r * math.sin(a), 0.002) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
        self._poly(img, cam, shadow, (40, 70, 40))
        for a, b in zip(trail, trail[1:]):
            cam.line(img, (*a, 0.004), (*b, 0.004), (255, 150, 0), 2)

        polys = list(self.world)
        if not fpv:
            polys += self._drone_polys(drone + (0, 0, 0.05), fwd, right, flying)
        depth_sorted = []
        for pts, n, color in polys:
            cp = cam.to_cam(pts)
            depth_sorted.append((cp[:, 2].mean(), cp, n, color))
        depth_sorted.sort(key=lambda t: -t[0])
        for _, cp, n, color in depth_sorted:
            clipped = cam.clip(list(cp))
            if len(clipped) >= 3:
                pts2 = np.array(cam.project(clipped), np.int32)
                cv2.fillPoly(img, [pts2], tuple(int(v * light) for v in _shade(color, n)), cv2.LINE_AA)
                cv2.polylines(img, [pts2], True, (20, 20, 20), 1, cv2.LINE_AA)
        return img

    def _poly(self, img, cam, pts, color):
        clipped = cam.clip(list(cam.to_cam(pts)))
        if len(clipped) >= 3:
            cv2.fillPoly(img, [np.array(cam.project(clipped), np.int32)], color, cv2.LINE_AA)

    def _drone_polys(self, pos, fwd, right, flying):
        polys = []
        for pts, n in _box_faces(0, 0, -0.04, 0.18, 0.18 * 1.3, 0.08):
            world_pts = [tuple(pos + right * px + fwd * py + np.array([0, 0, pz])) for px, py, pz in pts]
            polys.append((world_pts, right * n[0] + fwd * n[1] + np.array([0, 0, n[2]]), (70, 70, 80)))
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            c = pos + right * (sx * 0.22) + fwd * (sy * 0.22) + np.array([0, 0, 0.05])
            disc = [tuple(c + right * (0.1 * math.cos(a)) + fwd * (0.1 * math.sin(a)))
                    for a in np.linspace(0, 2 * math.pi, 10, endpoint=False)]
            color = (230, 60, 60) if sy > 0 else (200, 200, 210)
            if not flying:
                color = tuple(int(v * 0.6) for v in color)
            polys.append((disc, np.array([0, 0, 1.0]), color))
        return polys
