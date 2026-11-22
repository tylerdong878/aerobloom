"""Fake Tello for testing scripts without the drone.

Same methods the scripts use from djitellopy.Tello. The camera frame is a 3D
garden rendered on the GPU (render_gl), or with plain OpenCV (render_cv) when
OpenGL isn't available.

    TELLO_SIM=1   python scripts/fly_fullcontrol_drone.py   # chase cam
    TELLO_SIM=fpv python scripts/fly_fullcontrol_drone.py   # first person
    TELLO_SIM_RENDER=basic                                  # force the OpenCV renderer
    TELLO_SIM_RES=1920x1440                                 # GPU render size (default 1440x1080)
    TELLO_SIM_FOV=54.5                                      # horizontal field of view, deg (default 70)
    TELLO_SIM_HUD=0                                         # camera frames without text or minimap
"""
import atexit
import logging
import math
import os
import random
import subprocess
import sys
import threading
import time
from multiprocessing import shared_memory

import numpy as np

from . import render_worker, world

W, H = (int(v) for v in os.environ.get("TELLO_SIM_RES", "1440x1080").lower().split("x"))
MAX_SPEED = 1.0       # m/s at rc 100
MAX_YAW = 90.0        # deg/s at rc 100
MAX_TILT = 14.0       # deg at rc 100
MAX_ALT = 10.0
AUTO_LAND_S = 15      # real Tello lands after 15s without a command
LOW_BATTERY = 5
FOV_RANGE = (30, 120)
RADIUS = 0.24         # drone collision radius, m
PHYSICS_HZ = 200
RENDER_FPS = 60
BARO_BASE = 50.0      # m above sea level at the pad
G = 9.81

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
        self.fov = float(os.environ.get("TELLO_SIM_FOV", 70.0))  # horizontal; the Tello's 82.6 deg is diagonal
        self.fpv = os.environ.get("TELLO_SIM") == "fpv"
        self.rc = (0, 0, 0, 0)
        self.camera = self.CAMERA_FORWARD
        self.temp = 55.0
        self.env = None  # the garden's sky and season to draw (sim.caretaker.Garden.state()), or a summer day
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
        self.accel = (0.0, 0.0, 0.0)  # body frame: forward, right, up, m/s^2
        self.takeoff_z = 0.0
        self.flight_time = 0.0
        self.bump_until = 0.0
        self.last_cmd = time.time()
        # TELLO_SIM_ODOM_ERROR (0: exact) makes the reported speeds and yaw err like a real
        # Tello's: a scale error, noise, and a compass that drifts while flying
        k = float(os.environ.get("TELLO_SIM_ODOM_ERROR", 0))
        self.odom_error = k
        self.odom_scale = 1.0 + random.gauss(0, 0.06 * k)
        self.yaw_drift = random.gauss(0, 0.012 * k)   # deg/s
        self.yaw_error = 0.0

    def _physics(self):
        last = time.perf_counter()
        while True:
            time.sleep(1 / PHYSICS_HZ)
            now_pc = time.perf_counter()
            dt, last = min(0.05, now_pc - last), now_pc
            with self.lock:
                self.temp += ((85.0 if self.flying else 60.0) - self.temp) * _ease(dt, 120)
                if not self.flying:
                    self.vx = self.vy = self.vz = self.vyaw = self.pitch = self.roll = 0.0
                    self.accel = (0.0, 0.0, 0.0)
                    continue
                self.yaw_error += self.yaw_drift * dt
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
                pvx, pvy, pvz = self.vx, self.vy, self.vz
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
                ax, ay = (self.vx - pvx) / dt, (self.vy - pvy) / dt
                self.accel = (ax * math.sin(h) + ay * math.cos(h), ax * math.cos(h) - ay * math.sin(h),
                              (self.vz - pvz) / dt)
                self.flight_time += dt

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
                    "speed": math.hypot(self.vx, self.vy), "env": self.env}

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

    def get_current_state(self):
        """Same fields as the Tello's state packets (SDK 2.0 names and units)."""
        with self.lock:
            ground = _ground(self.x, self.y)
            fwd, right, up = self.accel
            north, east = self.vy, self.vx
            if self.odom_error and self.flying:
                e, k = math.radians(self.yaw_error), self.odom_scale
                noise = lambda: random.gauss(0, 0.04 * self.odom_error)
                north, east = (k * (north * math.cos(e) - east * math.sin(e)) + noise(),
                               k * (north * math.sin(e) + east * math.cos(e)) + noise())
            return {
                "pitch": round(self.pitch), "roll": round(self.roll),
                "yaw": round((self.heading + self.yaw_error + 180) % 360 - 180),
                # Tello reports these in dm/s, relative to the heading at power-on
                # Rounded down, like the real one's (0.28 m/s reads 2)
                "vgx": int(north * 10), "vgy": int(east * 10), "vgz": int(self.vz * 10),
                "templ": int(self.temp), "temph": int(self.temp) + 2,
                "tof": round((self.z - ground) * 100) + 10,
                "h": round((self.z - self.takeoff_z) * 100) if self.flying else 0,
                "bat": int(self.battery),
                "baro": round(BARO_BASE + self.z + random.gauss(0, 0.05), 2),
                "time": int(self.flight_time),
                # milli-g, body frame; resting reads agz around -1000 like the real sensor
                "agx": round(fwd / G * 1000 + random.gauss(0, 4), 2),
                "agy": round(right / G * 1000 + random.gauss(0, 4), 2),
                "agz": round(-1000 - up / G * 1000 + random.gauss(0, 4), 2),
            }

    def get_state_field(self, key):
        return self.get_current_state()[key]

    def get_pitch(self): return self.get_state_field("pitch")
    def get_roll(self): return self.get_state_field("roll")
    def get_yaw(self): return self.get_state_field("yaw")
    def get_speed_x(self): return self.get_state_field("vgx")
    def get_speed_y(self): return self.get_state_field("vgy")
    def get_speed_z(self): return self.get_state_field("vgz")
    def get_acceleration_x(self): return self.get_state_field("agx")
    def get_acceleration_y(self): return self.get_state_field("agy")
    def get_acceleration_z(self): return self.get_state_field("agz")
    def get_lowest_temperature(self): return self.get_state_field("templ")
    def get_highest_temperature(self): return self.get_state_field("temph")
    def get_temperature(self): return (self.get_lowest_temperature() + self.get_highest_temperature()) / 2
    def get_height(self): return self.get_state_field("h")
    def get_distance_tof(self): return self.get_state_field("tof")
    def get_barometer(self): return self.get_state_field("baro") * 100
    def get_flight_time(self): return self.get_state_field("time")

    def get_frame_read(self):
        return FrameRead(self)

    def set_video_direction(self, direction):
        with self.lock:
            self.camera = direction

    def takeoff(self):
        with self.lock:
            self.takeoff_z = _ground(self.x, self.y)
            self.flying, self.z = True, self.takeoff_z + 0.2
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

    def true_pose(self):
        """(x, y, z, heading): where the drone really is. heading deg, 0 = +y, clockwise."""
        with self.lock:
            return self.x, self.y, self.z, self.heading


class FrameRead:
    """Like djitellopy's BackgroundFrameRead: .frame is always the latest frame. Renders
    whatever `sim._snapshot()` returns, so anything with one can be drawn (aerobloom_sim's
    sim window draws the ROS drone with it)."""

    def __init__(self, sim):
        self.sim = sim
        self._frame = None
        self._ready = threading.Event()
        self._closing = False
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait()

    @property
    def frame(self):
        return self._frame

    def _run(self):
        try:
            self._run_worker()
        except Exception as e:
            if self._closing:
                return
            print(f"sim: render process failed ({e}), rendering in this process (slower)")
            self._run_inline()

    def _run_worker(self):
        proc = subprocess.Popen([sys.executable, "-c", "from sim.render_worker import main; main()", str(W), str(H)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        atexit.register(self._stop, proc)
        hello = render_worker.recv(proc.stdout)
        if hello is None:
            raise RuntimeError("render process exited")
        name, shape = hello
        shm = shared_memory.SharedMemory(name=name)
        if os.name == "posix":
            # the worker owns the segment; without this the parent's tracker warns about a leak at exit
            from multiprocessing import resource_tracker
            resource_tracker.unregister(shm._name, "shared_memory")
        slots = np.ndarray((2, *shape), np.uint8, shm.buf)
        sent = time.perf_counter()
        render_worker.send(proc.stdin, self.sim._snapshot())
        while True:
            slot = render_worker.recv(proc.stdout)
            if slot is None:
                print("sim: render process exited")
                return
            time.sleep(max(0.0, sent + 1 / RENDER_FPS - time.perf_counter()))
            # start the next frame before copying this one; the worker draws into the other slot
            sent = time.perf_counter()
            render_worker.send(proc.stdin, self.sim._snapshot())
            self._frame = slots[slot].copy()
            self._ready.set()

    def _stop(self, proc):
        # closing stdin lets the worker free its shared memory before exiting
        self._closing = True
        try:
            proc.stdin.close()
            proc.wait(timeout=2)
        except Exception:
            proc.kill()

    def _run_inline(self):
        renderer = render_worker.make_renderer(W, H)  # the GL context belongs to this thread
        while True:
            start = time.perf_counter()
            self._frame = render_worker.render(renderer, self.sim._snapshot())
            self._ready.set()
            time.sleep(max(0.0, start + 1 / RENDER_FPS - time.perf_counter()))
