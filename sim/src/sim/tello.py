"""Fake Tello for testing scripts without the drone.

Same methods the scripts use from djitellopy.Tello. The camera frame is a 3D
garden rendered on the GPU (render_gl), or with plain OpenCV (render_cv) when
OpenGL isn't available.

    TELLO_SIM=1   python scripts/fly_fullcontrol_drone.py   # chase cam
    TELLO_SIM=fpv python scripts/fly_fullcontrol_drone.py   # first person
    TELLO_SIM_RENDER=basic                                  # force the OpenCV renderer
    TELLO_SIM_RES=1920x1440                                 # GPU render size (default 1440x1080)
"""
import logging
import math
import os
import threading
import time

import cv2

from . import hud, world

W, H = (int(v) for v in os.environ.get("TELLO_SIM_RES", "1440x1080").lower().split("x"))
MAX_SPEED = 1.0       # m/s at rc 100
MAX_YAW = 90.0        # deg/s at rc 100
MAX_TILT = 14.0       # deg at rc 100
MAX_ALT = 10.0
AUTO_LAND_S = 15      # real Tello lands after 15s without a command
LOW_BATTERY = 5
FOV_RANGE = (30, 120)
DOWN_RES = (320, 240)  # real downward camera: grey, IR-sensitive
RADIUS = 0.24         # drone collision radius, m

COLLIDERS = world.colliders()


def _ease(dt, tau):
    return 1 - math.exp(-dt / tau)


def _hits(x, y, z):
    return any(x0 - RADIUS < x < x1 + RADIUS and y0 - RADIUS < y < y1 + RADIUS and z0 - 0.06 < z < z1 + 0.06
               for x0, y0, z0, x1, y1, z1 in COLLIDERS)


def _ground(x, y):
    """Height of whatever the drone would rest on at (x, y)."""
    return max([z1 for x0, y0, _, x1, y1, z1 in COLLIDERS
                if x0 - RADIUS < x < x1 + RADIUS and y0 - RADIUS < y < y1 + RADIUS] + [0.0])


class SimTello:
    LOGGER = logging.getLogger("sim")
    CAMERA_FORWARD = 0
    CAMERA_DOWNWARD = 1

    def __init__(self, *args, **kwargs):
        self.lock = threading.Lock()
        self.fov = 80.0
        self.fpv = os.environ.get("TELLO_SIM") == "fpv"
        self.rc = (0, 0, 0, 0)
        self.camera = self.CAMERA_FORWARD
        self._reset_state()
        threading.Thread(target=self._physics, daemon=True).start()

    def _reset_state(self):
        self.x = self.y = self.z = 0.0
        self.heading = 0.0          # deg, 0 = +y, clockwise
        self.vx = self.vy = self.vz = self.vyaw = 0.0
        self.pitch = self.roll = 0.0
        self.flying = False
        self.battery = 100.0
        self.trail = []
        self.bump_until = 0.0
        self.last_cmd = time.time()

    def _physics(self):
        dt = 0.02
        while True:
            time.sleep(dt)
            with self.lock:
                if not self.flying:
                    self.vx = self.vy = self.vz = self.vyaw = self.pitch = self.roll = 0.0
                    continue
                now = time.time()
                if now - self.last_cmd > AUTO_LAND_S:
                    print("sim: no command for 15s, auto-landing")
                    self.flying, self.z, self.rc = False, _ground(self.x, self.y), (0, 0, 0, 0)
                    continue
                if self.battery <= LOW_BATTERY:
                    print("sim: battery low, landing")
                    self.flying, self.z, self.rc = False, _ground(self.x, self.y), (0, 0, 0, 0)
                    continue

                lr, fb, ud, yaw = (v / 100 for v in self.rc)
                h = math.radians(self.heading)
                tx = (fb * math.sin(h) + lr * math.cos(h)) * MAX_SPEED
                ty = (fb * math.cos(h) - lr * math.sin(h)) * MAX_SPEED
                k, kz, kyaw = _ease(dt, 0.35), _ease(dt, 0.25), _ease(dt, 0.15)
                self.vx += (tx - self.vx) * k
                self.vy += (ty - self.vy) * k
                self.vz += (ud * MAX_SPEED - self.vz) * kz
                self.vyaw += (yaw * MAX_YAW - self.vyaw) * kyaw

                # move one axis at a time so the drone slides along whatever it hits
                bumped = False
                nx = self.x + self.vx * dt
                if _hits(nx, self.y, self.z):
                    self.vx, bumped = -self.vx * 0.3, True
                else:
                    self.x = nx
                ny = self.y + self.vy * dt
                if _hits(self.x, ny, self.z):
                    self.vy, bumped = -self.vy * 0.3, True
                else:
                    self.y = ny
                nz = min(MAX_ALT, max(0.2, self.z + self.vz * dt))
                if _hits(self.x, self.y, nz):
                    self.vz, bumped = 0.0, True
                else:
                    self.z = nz
                if bumped and now > self.bump_until:
                    print("sim: bump")
                if bumped:
                    self.bump_until = now + 0.6
                self.heading = (self.heading + self.vyaw * dt) % 360

                vf = self.vx * math.sin(h) + self.vy * math.cos(h)
                vr = self.vx * math.cos(h) - self.vy * math.sin(h)
                kt = _ease(dt, 0.35)
                self.pitch += (-(0.6 * vf + 0.4 * (fb * MAX_SPEED - vf)) / MAX_SPEED * MAX_TILT - self.pitch) * kt
                self.roll += ((0.6 * vr + 0.4 * (lr * MAX_SPEED - vr)) / MAX_SPEED * MAX_TILT - self.roll) * kt

                self.battery = max(0.0, self.battery - dt / 10)
                if not self.trail or math.dist(self.trail[-1], (self.x, self.y)) > 0.05:
                    self.trail = (self.trail + [(self.x, self.y)])[-2000:]

    def _snapshot(self):
        with self.lock:
            return {"x": self.x, "y": self.y, "z": self.z, "heading": self.heading,
                    "pitch": self.pitch, "roll": self.roll, "flying": self.flying,
                    "rc": self.rc, "trail": list(self.trail), "t": time.time(), "fov": self.fov,
                    "fpv": self.fpv, "down": self.camera == self.CAMERA_DOWNWARD, "battery": self.battery, "bump": time.time() < self.bump_until,
                    "speed": math.hypot(self.vx, self.vy)}

    def _animate(self, rc, seconds):
        self.rc, self.last_cmd = rc, time.time()
        time.sleep(seconds)
        self.rc, self.last_cmd = (0, 0, 0, 0), time.time()

    # djitellopy API

    def connect(self):
        print("sim: connected (fake Tello)")

    def get_battery(self):
        return int(self.battery)

    def streamon(self):
        pass

    def streamoff(self):
        pass

    def get_frame_read(self):
        return _FrameRead(self)

    def set_video_direction(self, direction):
        with self.lock:
            self.camera = direction

    def takeoff(self):
        with self.lock:
            self.flying, self.z = True, _ground(self.x, self.y) + 0.2
        self._animate((0, 0, 60, 0), 1.4)

    def land(self):
        ground = _ground(self.x, self.y)
        self._animate((0, 0, -60, 0), max(0.3, (self.z - ground - 0.2) / 0.6 + 0.3))
        with self.lock:
            self.flying, self.z = False, _ground(self.x, self.y)

    def emergency(self):
        print("sim: EMERGENCY, motors off")
        with self.lock:
            self.flying, self.z, self.rc = False, _ground(self.x, self.y), (0, 0, 0, 0)

    def send_rc_control(self, left_right, forward_back, up_down, yaw):
        clamp = lambda v: max(-100, min(100, int(v)))
        self.rc = tuple(clamp(v) for v in (left_right, forward_back, up_down, yaw))
        self.last_cmd = time.time()

    def _move(self, rc, cm):
        self._animate(rc, cm / 100 / (0.5 * MAX_SPEED) + 0.3)

    def move_forward(self, cm): self._move((0, 50, 0, 0), cm)
    def move_back(self, cm): self._move((0, -50, 0, 0), cm)
    def move_left(self, cm): self._move((-50, 0, 0, 0), cm)
    def move_right(self, cm): self._move((50, 0, 0, 0), cm)
    def move_up(self, cm): self._move((0, 0, 50, 0), cm)
    def move_down(self, cm): self._move((0, 0, -50, 0), cm)
    def rotate_clockwise(self, deg): self._animate((0, 0, 0, 50), deg / (0.5 * MAX_YAW) + 0.15)
    def rotate_counter_clockwise(self, deg): self._animate((0, 0, 0, -50), deg / (0.5 * MAX_YAW) + 0.15)

    def end(self):
        pass

    # sim only

    def change_fov(self, delta):
        with self.lock:
            self.fov = max(FOV_RANGE[0], min(FOV_RANGE[1], self.fov + delta))
            return self.fov

    def toggle_view(self):
        with self.lock:
            self.fpv = not self.fpv
            return self.fpv

    def reset(self):
        with self.lock:
            self._reset_state()
            self.rc = (0, 0, 0, 0)


def _make_renderer():
    if os.environ.get("TELLO_SIM_RENDER", "gpu") != "basic":
        try:
            from .render_gl import GLRenderer
            r = GLRenderer(W, H)
            print(f"sim: GPU renderer ({r.gpu})")
            return r
        except Exception as e:
            print(f"sim: GPU renderer unavailable ({e}), using basic renderer")
    from .render_cv import CVRenderer
    return CVRenderer(960, 720)


class _FrameRead:
    def __init__(self, sim):
        self.sim = sim
        self.renderer = None  # GL context has to be created in the thread that reads frames

    @property
    def frame(self):
        if self.renderer is None:
            self.renderer = _make_renderer()
        s = self.sim._snapshot()
        img = self.renderer.render(s, s["fpv"])
        if s["down"]:
            h, w = img.shape[:2]
            grey = cv2.cvtColor(cv2.resize(img, DOWN_RES, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
            img = cv2.resize(cv2.cvtColor(grey, cv2.COLOR_GRAY2RGB), (w, h), interpolation=cv2.INTER_LINEAR)
        view = "downward camera" if s["down"] else "first person" if s["fpv"] else "chase cam"
        hud.draw(img, s, f"SIMULATOR ({view}, {self.renderer.name})")
        return img
