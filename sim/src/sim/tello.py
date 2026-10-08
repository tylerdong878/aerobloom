"""Tiny fake Tello for testing scripts without the drone.

Same methods the scripts use from djitellopy.Tello. The "camera" frame is a
3D view of a small world (drawn with OpenCV) plus a top-down minimap.

    TELLO_SIM=1   python scripts/fly_cv.py   # chase camera behind the drone
    TELLO_SIM=fpv python scripts/fly_cv.py   # first person, like the Tello camera
"""
import logging
import math
import os
import threading
import time

import cv2
import numpy as np

W, H = 960, 720
MAX_SPEED = 1.0      # m/s at rc 100
MAX_YAW = 90.0       # deg/s at rc 100
HOVER_ALT = 0.8      # m after takeoff
AUTO_LAND_S = 15     # real Tello lands after 15s without a command

FOV = 80             # deg, horizontal
NEAR = 0.05          # m, near clip plane
GRID = 10            # grid spans -GRID..GRID m

# world objects: (center x, y), size (w, d, h), RGB color
BOXES = [
    ((2.5, 4.0), (1.0, 1.0, 1.0), (200, 60, 60)),
    ((-3.0, 6.0), (1.2, 0.8, 2.0), (60, 110, 220)),
    ((0.0, 9.0), (0.6, 0.6, 3.0), (230, 200, 50)),
    ((4.0, -3.0), (1.5, 1.5, 0.5), (150, 80, 200)),
    ((-5.0, -2.0), (0.8, 0.8, 1.5), (240, 140, 40)),
]
LIGHT = np.array([0.4, -0.5, 0.75]) / np.linalg.norm([0.4, -0.5, 0.75])


class SimTello:
    LOGGER = logging.getLogger("sim")

    def __init__(self, *args, **kwargs):
        self.x = self.y = 0.0     # m, y = forward at start
        self.z = 0.0              # m altitude
        self.heading = 0.0        # deg, 0 = +y, clockwise
        self.rc = (0, 0, 0, 0)
        self.flying = False
        self.battery = 100.0
        self.trail = []
        self.last_cmd = time.time()
        self.lock = threading.Lock()
        threading.Thread(target=self._physics, daemon=True).start()

    # --- physics ---------------------------------------------------------
    def _physics(self):
        dt = 0.02
        while True:
            time.sleep(dt)
            with self.lock:
                if not self.flying:
                    continue
                if time.time() - self.last_cmd > AUTO_LAND_S:
                    print("sim: no command for 15s, auto-landing")
                    self.flying, self.z, self.rc = False, 0.0, (0, 0, 0, 0)
                    continue
                lr, fb, ud, yaw = (v / 100 for v in self.rc)
                h = math.radians(self.heading)
                self.x += (fb * math.sin(h) + lr * math.cos(h)) * MAX_SPEED * dt
                self.y += (fb * math.cos(h) - lr * math.sin(h)) * MAX_SPEED * dt
                self.z = max(0.2, self.z + ud * MAX_SPEED * dt)
                self.heading = (self.heading + yaw * MAX_YAW * dt) % 360
                self.battery = max(0.0, self.battery - dt / 10)
                if not self.trail or math.dist(self.trail[-1], (self.x, self.y)) > 0.05:
                    self.trail = (self.trail + [(self.x, self.y)])[-2000:]

    def _animate(self, rc, seconds):
        # used by takeoff/move_* etc: blocks like the real commands do
        self.rc, self.last_cmd = rc, time.time()
        time.sleep(seconds)
        self.rc, self.last_cmd = (0, 0, 0, 0), time.time()

    # --- djitellopy API --------------------------------------------------
    def connect(self):
        print("sim: connected (fake Tello)")

    def get_battery(self):
        return int(self.battery)

    def streamon(self):
        pass

    def streamoff(self):
        pass

    def get_frame_read(self):
        return _FrameRead(self, fpv=os.environ.get("TELLO_SIM") == "fpv")

    def takeoff(self):
        with self.lock:
            self.flying, self.z = True, 0.2
        self._animate((0, 0, 50, 0), (HOVER_ALT - 0.2) / (0.5 * MAX_SPEED))

    def land(self):
        self._animate((0, 0, 0, 0), 1)
        with self.lock:
            self.flying, self.z = False, 0.0

    def emergency(self):
        print("sim: EMERGENCY, motors off")
        with self.lock:
            self.flying, self.z, self.rc = False, 0.0, (0, 0, 0, 0)

    def send_rc_control(self, left_right, forward_back, up_down, yaw):
        clamp = lambda v: max(-100, min(100, int(v)))
        self.rc = tuple(clamp(v) for v in (left_right, forward_back, up_down, yaw))
        self.last_cmd = time.time()

    def _move(self, rc, cm):
        self._animate(rc, cm / 100 / (0.5 * MAX_SPEED))

    def move_forward(self, cm): self._move((0, 50, 0, 0), cm)
    def move_back(self, cm): self._move((0, -50, 0, 0), cm)
    def move_left(self, cm): self._move((-50, 0, 0, 0), cm)
    def move_right(self, cm): self._move((50, 0, 0, 0), cm)
    def move_up(self, cm): self._move((0, 0, 50, 0), cm)
    def move_down(self, cm): self._move((0, 0, -50, 0), cm)
    def rotate_clockwise(self, deg): self._animate((0, 0, 0, 50), deg / (0.5 * MAX_YAW))
    def rotate_counter_clockwise(self, deg): self._animate((0, 0, 0, -50), deg / (0.5 * MAX_YAW))

    def end(self):
        pass


# --- rendering -------------------------------------------------------------

def _box_faces(cx, cy, z0, w, d, h):
    """Faces of an axis-aligned box as (4 corner points, outward normal)."""
    x0, x1, y0, y1, z1 = cx - w / 2, cx + w / 2, cy - d / 2, cy + d / 2, z0 + h
    return [
        ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1)),
        ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0)),
        ([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], (0, 1, 0)),
        ([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], (-1, 0, 0)),
        ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0)),
    ]


def _shade(color, normal):
    k = 0.45 + 0.55 * max(0.0, float(np.dot(normal, LIGHT)))
    return tuple(int(c * k) for c in color)


class _Camera:
    def __init__(self, pos, target):
        self.pos = np.asarray(pos, float)
        f = np.asarray(target, float) - self.pos
        self.f = f / np.linalg.norm(f)
        r = np.cross(self.f, (0, 0, 1))
        self.r = r / np.linalg.norm(r)
        self.u = np.cross(self.r, self.f)
        self.focal = (W / 2) / math.tan(math.radians(FOV / 2))

    def to_cam(self, pts):
        d = np.asarray(pts, float) - self.pos
        return np.stack([d @ self.r, d @ self.u, d @ self.f], axis=-1)

    def project(self, cam_pts):
        return [(int(W / 2 + self.focal * x / z), int(H / 2 - self.focal * y / z)) for x, y, z in cam_pts]

    def clip(self, cam_pts):
        """Clip a polygon against the near plane (Sutherland-Hodgman)."""
        out = []
        n = len(cam_pts)
        for i in range(n):
            a, b = cam_pts[i], cam_pts[(i + 1) % n]
            a_in, b_in = a[2] >= NEAR, b[2] >= NEAR
            if a_in:
                out.append(a)
            if a_in != b_in:
                t = (NEAR - a[2]) / (b[2] - a[2])
                out.append(a + (b - a) * t)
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


class _FrameRead:
    """reader.frame renders the scene on access. RGB, like djitellopy's frames."""

    def __init__(self, sim, fpv=False):
        self.sim = sim
        self.fpv = fpv
        self.world = []  # (points, normal, color) for static boxes
        for (cx, cy), (w, d, h), color in BOXES:
            for pts, n in _box_faces(cx, cy, 0.0, w, d, h):
                self.world.append((pts, n, color))

    @property
    def frame(self):
        s = self.sim
        with s.lock:
            trail = list(s.trail)
            x, y, z, hdg, flying, rc = s.x, s.y, s.z, s.heading, s.flying, s.rc

        h = math.radians(hdg)
        fwd = np.array([math.sin(h), math.cos(h), 0.0])
        right = np.array([math.cos(h), -math.sin(h), 0.0])
        drone = np.array([x, y, z])

        if self.fpv:
            eye = drone + fwd * 0.1 + (0, 0, 0.02)
            cam = _Camera(eye, eye + fwd)
        else:
            eye = drone - fwd * 2.5 + (0, 0, 1.2)
            eye[2] = max(eye[2], 0.4)
            cam = _Camera(eye, drone + fwd * 1.0)

        img = self._sky_and_ground(cam)

        # grid
        for i in range(-GRID, GRID + 1):
            c = (110, 150, 110) if i else (160, 200, 160)
            cam.line(img, (i, -GRID, 0), (i, GRID, 0), c)
            cam.line(img, (-GRID, i, 0), (GRID, i, 0), c)

        # landing pad + trail on the ground
        self._poly(img, cam, [(-0.4, -0.4, 0.001), (0.4, -0.4, 0.001), (0.4, 0.4, 0.001), (-0.4, 0.4, 0.001)], (230, 230, 230))

        # shadow right under the drone
        r = 0.25
        shadow = [(x + r * math.cos(a), y + r * math.sin(a), 0.002) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
        self._poly(img, cam, shadow, (40, 70, 40))

        # H on the pad, then the flight trail
        cam.line(img, (-0.2, -0.25, 0.003), (-0.2, 0.25, 0.003), (40, 40, 40), 3)
        cam.line(img, (0.2, -0.25, 0.003), (0.2, 0.25, 0.003), (40, 40, 40), 3)
        cam.line(img, (-0.2, 0, 0.003), (0.2, 0, 0.003), (40, 40, 40), 3)
        for a, b in zip(trail, trail[1:]):
            cam.line(img, (*a, 0.004), (*b, 0.004), (255, 150, 0), 2)

        # everything with depth, far to near
        polys = list(self.world)
        if not self.fpv:
            # +5 cm so the body sits on the ground instead of in it when landed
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
                cv2.fillPoly(img, [pts2], _shade(color, n), cv2.LINE_AA)
                cv2.polylines(img, [pts2], True, (20, 20, 20), 1, cv2.LINE_AA)

        self._minimap(img, trail, x, y, h, flying)

        lines = [
            f"SIMULATOR ({'first person' if self.fpv else 'chase cam'})",
            f"{'FLYING' if flying else 'LANDED'}   alt {z:.1f} m   heading {hdg:.0f} deg",
            f"pos x {x:+.1f} m  y {y:+.1f} m   rc {rc}",
        ]
        for i, t in enumerate(lines):
            cv2.putText(img, t, (11, H - 69 + i * 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(img, t, (10, H - 70 + i * 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
        return img

    def _poly(self, img, cam, pts, color):
        clipped = cam.clip(list(cam.to_cam(pts)))
        if len(clipped) >= 3:
            cv2.fillPoly(img, [np.array(cam.project(clipped), np.int32)], color, cv2.LINE_AA)

    def _sky_and_ground(self, cam):
        img = np.empty((H, W, 3), np.uint8)
        # sky gradient
        t = np.linspace(0, 1, H)[:, None]
        img[:] = (np.array([120, 170, 230]) * (1 - t) + np.array([200, 225, 250]) * t)[:, None, :].astype(np.uint8)
        # big ground quad, clipped to the view
        g = 60
        self._poly(img, cam, [(-g, -g, 0), (g, -g, 0), (g, g, 0), (-g, g, 0)], (70, 120, 70))
        return img

    def _drone_polys(self, pos, fwd, right, flying):
        # scaled up ~2x so it's visible from the chase cam
        polys = []
        body = 0.18
        cx, cy, cz = pos
        for pts, n in _box_faces(0, 0, -0.04, body, body * 1.3, 0.08):
            world_pts = [tuple(pos + right * px + fwd * py + np.array([0, 0, pz])) for px, py, pz in pts]
            n_world = right * n[0] + fwd * n[1] + np.array([0, 0, n[2]])
            polys.append((world_pts, n_world, (70, 70, 80)))
        # rotors: flat discs on the four corners, front two red
        arm = 0.22
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            c = pos + right * (sx * arm) + fwd * (sy * arm) + np.array([0, 0, 0.05])
            disc = [tuple(c + right * (0.1 * math.cos(a)) + fwd * (0.1 * math.sin(a)))
                    for a in np.linspace(0, 2 * math.pi, 10, endpoint=False)]
            color = (230, 60, 60) if sy > 0 else (200, 200, 210)
            if not flying:
                color = tuple(int(v * 0.6) for v in color)
            polys.append((disc, np.array([0, 0, 1.0]), color))
        return polys

    def _minimap(self, img, trail, x, y, h, flying):
        size, scale = 200, 9  # px, px per m
        ox, oy = W - size - 10, 10
        mm = img[oy:oy + size, ox:ox + size]
        mm[:] = (mm * 0.3).astype(np.uint8)
        c = size // 2
        to_px = lambda px, py: (int(c + px * scale), int(c - py * scale))
        for (bx, by), (bw, bd, _), color in BOXES:
            cv2.rectangle(mm, to_px(bx - bw / 2, by + bd / 2), to_px(bx + bw / 2, by - bd / 2), color, -1)
        for a, b in zip(trail, trail[1:]):
            cv2.line(mm, to_px(*a), to_px(*b), (255, 150, 0), 1)
        tip = to_px(x + math.sin(h) * 0.8, y + math.cos(h) * 0.8)
        cv2.arrowedLine(mm, to_px(x, y), tip, (0, 255, 0) if flying else (180, 180, 180), 2, tipLength=0.5)
        cv2.rectangle(img, (ox, oy), (ox + size, oy + size), (255, 255, 255), 1)
