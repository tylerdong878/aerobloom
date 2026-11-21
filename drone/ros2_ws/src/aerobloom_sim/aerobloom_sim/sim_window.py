import json
import math
import threading
import time

import cv2
import numpy as np
import pygame
import rclpy
from aerobloom_drone.keyboard_teleop import CONTROLS, FPS, MOVE_KEYS, SPEEDS, KeyboardTeleop
from aerobloom_interfaces.msg import TelloState
from geometry_msgs.msg import PoseStamped, Twist
from rclpy.duration import Duration
from rclpy.executors import SingleThreadedExecutor
from rclpy.parameter import Parameter
from rclpy.parameter_client import AsyncParameterClient
from rclpy.qos import DurabilityPolicy, QoSProfile
from sim.tello import H, W, FrameRead
from std_msgs.msg import String

SIM_SPEEDS = [(0, "paused"), (1, "real time"), (60, "1 h/min"), (1440, "1 day/min"),
              (8760, "1 year/h")]
WEATHERS = ["normal", "rainy", "drought", "heatwave"]
SEASON_KEYS = {pygame.K_F1: "spring", pygame.K_F2: "summer", pygame.K_F3: "autumn",
               pygame.K_F4: "winter"}
SIM_CONTROLS = [
    ("C", "swap chase cam / drone camera"),
    ("[ / ]", "slower / faster garden time"),
    ("F1-F4", "spring, summer, autumn, winter"),
    ("K", "skip ahead 3 hours"),
    ("N", "next weather"),
    ("- / =", "colder / warmer"),
    ("G", "show / hide the garden panel"),
]
INSET_H = 264  # the small view's height; its width keeps the picture's shape
GARDEN_STALE_S = 5.0  # no garden/state for this long: the garden node isn't running
NO_GARDEN = "No simulated garden: the garden node isn't running (sim.launch.py garden:=true)"


class SimWindow(KeyboardTeleop):
    """keyboard_teleop for the sim, in a window that shows it: a chase cam of the drone in
    the garden (with the sim's minimap) and the drone's own camera, swapped with C.

    Same keys and topics as keyboard_teleop, so don't run both. It also runs the simulated
    garden (the garden node's time speed, season, weather and temperature), and draws its
    time of day, season and weather.
    """

    def __init__(self):
        super().__init__()
        self.view_lock_ = threading.Lock()
        self.pose_ = None
        self.tello_state_ = None
        self.rc_ = (0, 0, 0, 0)
        self.trail_ = []
        self.speed_ = 0.0
        self.garden_ = None  # the garden node's latest garden/state, with "received"
        self.garden_params_ = AsyncParameterClient(self, "garden")
        self.jump_pub_ = self.create_publisher(String, "garden/jump", 10)
        self.create_subscription(PoseStamped, "sim/pose", self.pose_callback, 10)
        self.create_subscription(TelloState, "tello/state", self.tello_callback, 10)
        self.create_subscription(Twist, "cmd_vel", self.cmd_callback, 10)
        self.create_subscription(String, "garden/state", self.garden_callback,
                                 QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))

    def pose_callback(self, msg):
        p, q = msg.pose.position, msg.pose.orientation
        yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
        now = time.time()
        with self.view_lock_:
            if self.pose_ is not None:
                x0, y0, _, _, t0 = self.pose_
                if now > t0:
                    self.speed_ = math.hypot(p.x - x0, p.y - y0) / (now - t0)
            self.pose_ = (p.x, p.y, p.z, (90.0 - math.degrees(yaw)) % 360, now)
            if not self.trail_ or math.dist(self.trail_[-1], (p.x, p.y)) > 0.05:
                self.trail_ = (self.trail_ + [(p.x, p.y)])[-2000:]

    def tello_callback(self, msg):
        self.tello_state_ = msg

    def cmd_callback(self, msg):
        self.rc_ = (round(-msg.linear.y * 100), round(msg.linear.x * 100),
                    round(msg.linear.z * 100), round(-msg.angular.z * 100))

    def _snapshot(self):
        """What the sim renderer draws, from the ROS topics (see sim.tello.FrameRead)."""
        with self.view_lock_:
            x, y, z, heading, _ = self.pose_ or (0.0, 0.0, 0.0, 0.0, 0.0)
            trail, speed = list(self.trail_), self.speed_
        st = self.tello_state_
        return {"x": x, "y": y, "z": z, "heading": heading,
                "pitch": float(st.pitch) if st else 0.0, "roll": float(st.roll) if st else 0.0,
                "flying": bool(st and st.tof > 15), "rc": self.rc_, "trail": trail,
                "t": time.time(), "fov": 70.0, "fpv": False, "down": False,
                "battery": float(st.bat) if st else 100.0, "bump": False, "speed": speed,
                "env": self.garden()}

    # The simulated garden: the garden node

    def garden_callback(self, msg):
        self.garden_ = {**json.loads(msg.data), "received": time.time()}

    def garden(self):
        """The garden's latest state, or None if the garden node isn't running."""
        garden = self.garden_
        if garden is None or time.time() - garden["received"] > GARDEN_STALE_S:
            return None
        return garden

    def set_garden(self, **changes):
        def done(future):
            for result in future.result().results:
                if not result.successful:
                    self.get_logger().warn(f"The garden refused: {result.reason}")

        params = [Parameter(name, value=value) for name, value in changes.items()]
        self.garden_params_.set_parameters(params).add_done_callback(done)
        # Shown at once, so a second press before the next garden/state builds on this one
        self.garden_ = {**self.garden_, **changes}

    def garden_key(self, key):
        """A garden control key's note for the screen, or None if it isn't one."""
        keys = (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET, pygame.K_k, pygame.K_n,
                pygame.K_MINUS, pygame.K_EQUALS, *SEASON_KEYS)
        if key not in keys:
            return None
        garden = self.garden()
        if garden is None:
            return NO_GARDEN
        if key in (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
            speeds = [s for s, _ in SIM_SPEEDS]
            i = min(range(len(speeds)), key=lambda j: abs(speeds[j] - garden["speed"]))
            i = max(0, min(len(speeds) - 1, i + (1 if key == pygame.K_RIGHTBRACKET else -1)))
            self.set_garden(speed=speeds[i])
            return f"Garden time: {SIM_SPEEDS[i][1]}"
        if key in SEASON_KEYS or key == pygame.K_k:
            to = SEASON_KEYS.get(key, "+3h")
            self.jump_pub_.publish(String(data=to))
            return f"Jumping to {to}" if key in SEASON_KEYS else "Skipping ahead 3 hours"
        if key == pygame.K_n:
            weather = WEATHERS[(WEATHERS.index(garden["weather"]) + 1) % len(WEATHERS)]
            self.set_garden(weather=weather)
            return f"Weather: {weather}"
        offset = garden["temp_offset_c"] + (1 if key == pygame.K_EQUALS else -1)
        offset = float(max(-10, min(10, offset)))
        self.set_garden(temp_offset_c=offset)
        return f"Temperature {offset:+.0f} °C"

    def garden_rows(self):
        """The Garden panel: (setting, now, keys) rows, or None without the garden node."""
        g = self.garden()
        if g is None:
            return None
        when = time.strftime("%a %b %d  %H:%M", time.strptime(g["sim_time"][:16], "%Y-%m-%dT%H:%M"))
        speed = dict(SIM_SPEEDS).get(g["speed"], f"x{g['speed']}")
        falling = "snowing" if g["snowing"] else "raining" if g["raining"] else "dry"
        ground = [f"{g['snow_cm']:.0f} cm of snow"] if g["snow_cm"] >= 0.5 else []
        if g["wetness"] >= 0.05:
            ground.append(f"{g['wetness']:.0%} wet")
        sun = f"{g['light_lux'] / 1000:.0f} klx" if g["light_lux"] > 0 else "night"
        return [
            ("Time", f"{when}  {g['season']}", "F1-F4  K"),
            ("Speed", speed, "[ ]"),
            ("Weather", f"{g['weather']}, {falling}, {g['cloud_cover']:.0%} cloud", "N"),
            ("Air", f"{g['air_temp_c']:.1f} °C ({g['temp_offset_c']:+.0f})  {g['humidity_pct']:.0f}% RH",
             "- ="),
            ("Sun", sun, ""),
            ("Ground", ", ".join(ground) or "dry", ""),
            ("Soil", "  ".join(f"{i + 1}: {m:.0f}%" for i, m in enumerate(g["bed_moisture_pct"])), ""),
        ]

    def camera_frame(self):
        with self.lock_:
            jpeg = self.jpeg_
        if jpeg is None:
            return None
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        return None if frame is None else cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)


def garden_panel(screen, text, rows, pos):
    """The simulated garden's settings and what it's like now. Returns the panel's bottom."""
    x, y = pos
    rows = rows or [("", "Not running (sim.launch.py garden:=true)", "")]
    height = 34 + 24 * len(rows)
    panel = pygame.Surface((560, height), pygame.SRCALPHA)
    panel.fill((0, 0, 0, 170))
    screen.blit(panel, (x, y))
    text("GARDEN", (x + 12, y + 8), (170, 230, 170))
    text("G hides", (x + 470, y + 8), (150, 150, 150))
    for i, (label, value, keys) in enumerate(rows):
        row = y + 32 + i * 24
        text(label, (x + 12, row), (200, 200, 200))
        text(value, (x + 96, row))
        text(keys, (x + 470, row), (255, 220, 80))
    return y + height


def fitted(rgb, width, height):
    """The picture scaled to fit width x height without stretching, as a pygame surface."""
    k = min(width / rgb.shape[1], height / rgb.shape[0])
    size = (max(1, round(rgb.shape[1] * k)), max(1, round(rgb.shape[0] * k)))
    if rgb.shape[1::-1] != size:
        rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    return pygame.image.frombuffer(np.ascontiguousarray(rgb).tobytes(), size, "RGB")


def run(node, chase):
    """pygame loop, like keyboard_teleop's. Returns whether still flying."""
    pygame.init()
    screen = pygame.display.set_mode((W, H), pygame.RESIZABLE)
    pygame.display.set_caption("AeroBloom sim - H for controls")
    font = pygame.font.SysFont(None, 26)
    clock = pygame.time.Clock()

    held = set()
    flying = False
    sync_after = 0.0
    speed = SPEEDS[pygame.K_2]
    show_controls = True
    show_garden = True
    swapped = False  # drone camera big, chase cam small
    message, message_until = "", 0.0

    def text(t, pos, colour=(255, 255, 255)):
        shadow = font.render(t, True, (0, 0, 0))
        screen.blit(shadow, (pos[0] + 1, pos[1] + 1))
        screen.blit(font.render(t, True, colour), pos)

    running = True
    while running and rclpy.ok():
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.WINDOWFOCUSLOST:
                held.clear()
            elif event.type == pygame.KEYUP:
                held.discard(event.key)
            elif event.type == pygame.KEYDOWN:
                held.add(event.key)
                key, note = event.key, None
                if key == pygame.K_ESCAPE:
                    running = False
                elif key == pygame.K_t and not flying:
                    node.send("takeoff")
                    flying, show_controls = True, False
                    sync_after = time.time() + 8.0
                elif key == pygame.K_l and flying:
                    node.cancel_nav()
                    node.send("land")
                    flying = False
                    sync_after = time.time() + 8.0
                elif key == pygame.K_BACKSPACE:
                    node.cancel_nav()
                    node.send("emergency")
                    flying = False
                elif key in (pygame.K_h, pygame.K_TAB):
                    show_controls = not show_controls
                elif key in SPEEDS:
                    speed = SPEEDS[key]
                    note = f"Speed {speed}"
                elif key == pygame.K_p:
                    note = node.photo()
                elif key == pygame.K_v:
                    note = node.toggle_video()
                elif key == pygame.K_b:
                    node.send("toggle_camera")
                    note = "Switching camera"
                elif key == pygame.K_c:
                    swapped = not swapped
                elif key == pygame.K_g:
                    show_garden = not show_garden
                else:
                    note = node.garden_key(key)
                if note:
                    message, message_until = note, time.time() + 2

        airborne = node.airborne()
        if time.time() > sync_after and airborne is not None and airborne != flying:
            flying = airborne
            message, message_until = ("Took off" if flying else "Landed"), time.time() + 2
        if flying and node.nav_active() and held & MOVE_KEYS:
            node.cancel_nav()
            message, message_until = "Navigation cancelled", time.time() + 2
        if flying and not node.nav_active():
            def axis(pos, neg):
                return ((pos in held) - (neg in held)) * speed
            node.send_rc(axis(pygame.K_d, pygame.K_a), axis(pygame.K_w, pygame.K_s),
                         axis(pygame.K_UP, pygame.K_DOWN), axis(pygame.K_RIGHT, pygame.K_LEFT))

        chase_frame, camera = chase.frame, node.camera_frame()
        big, small = (camera, chase_frame) if swapped else (chase_frame, camera)
        screen = pygame.display.get_surface()
        sw, sh = screen.get_size()
        inset_h = max(120, round(INSET_H * sh / H))
        vx, vy, vw, vh = 0, 0, sw, sh
        screen.fill((24, 24, 28))
        if big is not None:
            view = fitted(big, sw, sh)
            vw, vh = view.get_size()
            vx, vy = (sw - vw) // 2, (sh - vh) // 2
            screen.blit(view, (vx, vy))
        if small is not None:
            inset = fitted(small, sw // 2, inset_h)
            screen.blit(inset, (12, 12))
            pygame.draw.rect(screen, (230, 230, 230),
                             (11, 11, inset.get_width() + 2, inset.get_height() + 2), 1)
        text("chase cam (C)" if swapped else "drone camera (C)", (18, 12 + inset_h - 26))

        battery = node.battery_
        state = ("AUTO" if node.nav_active() else "FLYING") if flying else "LANDED"
        y = inset_h + 24
        text(f"Battery {'--' if battery is None else battery}%   {state}   speed {speed}",
             (12, y), (255, 80, 60) if battery is not None and battery < 20 else (255, 255, 0))
        y += 30
        if show_garden:
            y = garden_panel(screen, text, node.garden_rows(), (12, y)) + 8
        if node.video_ is not None:
            secs = int(time.time() - node.video_start_)
            text(f"REC {secs // 60:02d}:{secs % 60:02d}", (12, y), (255, 60, 60))
            y += 26
        if time.time() < message_until:
            text(message, (12, y))
        # Right-hand side, under the sim's minimap (top right); its status text is bottom left
        left, top = max(12, vx + vw - 572), vy + round(222 * vh / 720)
        if show_controls:
            rows = CONTROLS + SIM_CONTROLS
            panel = pygame.Surface((560, 24 * len(rows) + 16), pygame.SRCALPHA)
            panel.fill((0, 0, 0, 170))
            screen.blit(panel, (left, top))
            for i, (keys, action) in enumerate(rows):
                text(keys, (left + 12, top + 8 + i * 24), (255, 220, 80))
                text(action, (left + 152, top + 8 + i * 24))
        else:
            text("H for controls", (left + 12, top + 8), (200, 200, 200))
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    return flying


def main(args=None):
    rclpy.init(args=args)
    node = SimWindow()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spinner = threading.Thread(target=executor.spin, daemon=True)
    spinner.start()
    chase = FrameRead(node)  # the sim renderer, in its own process, drawing this node's view

    flying = False
    try:
        flying = run(node, chase)
    except KeyboardInterrupt:
        pass
    finally:
        node.stop_video()
        node.cancel_nav()
        if flying:
            node.send("land")
            node.command_pub_.wait_for_all_acked(Duration(seconds=2))
        executor.shutdown()
        spinner.join(timeout=2)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
