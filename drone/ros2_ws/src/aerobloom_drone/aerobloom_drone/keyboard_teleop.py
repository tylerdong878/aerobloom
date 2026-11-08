import queue
import threading
import time
from datetime import datetime
from pathlib import Path

import av
import cv2
import numpy as np
import pygame
import rclpy
from aerobloom_interfaces.msg import TelloState
from geometry_msgs.msg import Twist
from rclpy.duration import Duration
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage
from std_msgs.msg import Bool, Empty, Int32, String

SPEEDS = {pygame.K_1: 30, pygame.K_2: 50, pygame.K_3: 80}
MOVE_KEYS = {pygame.K_w, pygame.K_a, pygame.K_s, pygame.K_d,
             pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT}
FPS = 30

CONTROLS = [
    ("T / L", "take off / land"),
    ("W A S D", "forward, left, back, right"),
    ("Up / Down", "climb / descend"),
    ("Left / Right", "rotate"),
    ("1 2 3", "speed: slow, normal, fast"),
    ("P", "photo"),
    ("V", "start / stop video"),
    ("B", "front / bottom camera"),
    ("H or Tab", "show / hide this"),
    ("Esc", "land and quit"),
    ("Backspace", "EMERGENCY motor stop"),
    ("RViz goal", "fly there (AUTO); a move key cancels"),
]


class Recorder:
    """H.264 (libx264) via PyAV, encoded on a background thread so callbacks don't stall."""

    def __init__(self, path, w, h):
        self.out = av.open(str(path), "w")
        self.stream = self.out.add_stream("libx264", rate=FPS)
        self.stream.width, self.stream.height, self.stream.pix_fmt = w, h, "yuv420p"
        self.stream.options = {"crf": "18", "preset": "veryfast"}
        self.frames = queue.Queue(maxsize=FPS * 3)
        self.start, self.written = time.time(), 0
        self.thread = threading.Thread(target=self._encode, daemon=True)
        self.thread.start()

    def _encode(self):
        try:
            while (bgr := self.frames.get()) is not None:
                for packet in self.stream.encode(av.VideoFrame.from_ndarray(bgr, format="bgr24")):
                    self.out.mux(packet)
            for packet in self.stream.encode():
                self.out.mux(packet)
        except Exception as e:
            print("video encoding failed:", e)
        finally:
            self.out.close()

    def write(self, bgr):
        # repeat or skip frames by wall clock so playback is real speed even if frames
        # arrive unevenly
        due = int((time.time() - self.start) * FPS) + 1
        if due <= self.written or not self.thread.is_alive():
            return
        for _ in range(due - self.written):
            try:
                self.frames.put_nowait(bgr)
            except queue.Full:
                break
        self.written = due

    def release(self):
        try:
            self.frames.put(None, timeout=2)
        except queue.Full:
            pass
        self.thread.join(timeout=10)


class KeyboardTeleop(Node):
    """Keyboard teleop for the Tello, the ROS version of fly_fullcontrol_drone.py.

    Publishes what the keys ask for; camera_feed_publisher owns the Tello and carries
    it out, since only one process can bind the Tello's UDP ports.

        cmd_vel         geometry_msgs/Twist, every frame while flying. x forward, y left,
                        z up, angular.z counter-clockwise, as a fraction of full stick (-1..1)
        tello/command   std_msgs/String: takeoff, land, emergency, toggle_camera

    Photos and videos are taken from the published camera topic.
    """

    def __init__(self):
        super().__init__("keyboard_teleop")

        self.declare_parameter("media_dir", "media")
        self.media_dir_ = Path(self.get_parameter("media_dir").value).expanduser()

        self.cmd_vel_pub_ = self.create_publisher(Twist, "cmd_vel", 10)
        self.command_pub_ = self.create_publisher(String, "tello/command", 10)
        self.create_subscription(Int32, "tello/battery", self.battery_callback, 10)
        # Something else (the inspector) may take off or land, so follow the drone itself
        self.create_subscription(TelloState, "tello/state", self.state_callback, 10)
        self.state_ = None
        # The navigator (or the inspector) drives cmd_vel while it is active; any movement
        # key takes it back
        self.nav_cancel_pub_ = self.create_publisher(Empty, "nav/cancel", 10)
        self.auto_until_ = {}
        for topic in ("nav/active", "inspection/active"):
            self.create_subscription(
                Bool, topic, lambda msg, topic=topic: self.nav_callback(topic, msg), 10)
        self.create_subscription(
            CompressedImage, "camera/image_raw/compressed", self.image_callback,
            qos_profile_sensor_data)

        self.battery_ = None
        self.lock_ = threading.Lock()
        self.jpeg_ = None
        self.video_ = None
        self.video_size_ = None
        self.video_start_ = 0.0

    def battery_callback(self, msg):
        self.battery_ = msg.data

    def state_callback(self, msg):
        self.state_ = (msg.tof, time.time())

    def airborne(self):
        """Whether the Tello says it is flying (ToF reads 10 on the ground), or None if unknown."""
        if self.state_ is None or time.time() - self.state_[1] > 1.0:
            return None
        return self.state_[0] > 15

    def nav_callback(self, topic, msg):
        # They republish at 2 Hz, so a crashed node stops counting as active
        self.auto_until_[topic] = time.time() + 1.5 if msg.data else 0.0

    def nav_active(self):
        return any(time.time() < t for t in self.auto_until_.values())

    def cancel_nav(self):
        if self.nav_active():
            self.nav_cancel_pub_.publish(Empty())
            self.auto_until_.clear()

    def image_callback(self, msg):
        with self.lock_:
            self.jpeg_ = bytes(msg.data)
            if self.video_ is None:
                return
            frame = cv2.imdecode(np.frombuffer(self.jpeg_, np.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                return
            if frame.shape[1::-1] != self.video_size_:
                # keeps the recording one size across camera switches
                frame = cv2.resize(frame, self.video_size_, interpolation=cv2.INTER_LINEAR)
            self.video_.write(frame)

    def send(self, command):
        self.command_pub_.publish(String(data=command))

    def send_rc(self, left_right, forward_back, up_down, yaw):
        """Takes Tello rc values (-100..100, right and clockwise positive)."""
        msg = Twist()
        msg.linear.x = forward_back / 100
        msg.linear.y = -left_right / 100
        msg.linear.z = up_down / 100
        msg.angular.z = -yaw / 100
        self.cmd_vel_pub_.publish(msg)

    def media_path(self, ext):
        self.media_dir_.mkdir(parents=True, exist_ok=True)
        return self.media_dir_ / f"{datetime.now():%Y%m%d-%H%M%S}.{ext}"

    def photo(self):
        with self.lock_:
            jpeg = self.jpeg_
        if jpeg is None:
            return "No camera frames yet"
        path = self.media_path("jpg")
        path.write_bytes(jpeg)
        self.get_logger().info(f"photo: {path}")
        return f"Saved {path.name}"

    def toggle_video(self):
        with self.lock_:
            video, self.video_ = self.video_, None
            if video is None:
                if self.jpeg_ is None:
                    return "No camera frames yet"
                frame = cv2.imdecode(np.frombuffer(self.jpeg_, np.uint8), cv2.IMREAD_COLOR)
                h, w = frame.shape[:2]
                path = self.media_path("mp4")
                try:
                    self.video_ = Recorder(path, w, h)
                except Exception as exc:
                    self.get_logger().error(f"could not start video: {exc}")
                    return "Could not start video"
                self.video_size_, self.video_start_ = (w, h), time.time()
                self.get_logger().info(f"recording: {path}")
                return "Recording"
        video.release()
        self.get_logger().info("video saved")
        return "Video saved"

    def stop_video(self):
        if self.video_ is not None:
            self.toggle_video()


def run(node):
    """pygame loop. Keys only count while this window has focus. Returns whether still flying."""
    pygame.init()
    screen = pygame.display.set_mode((520, 400))
    pygame.display.set_caption("Tello teleop - H for controls")
    font = pygame.font.SysFont(None, 26)
    clock = pygame.time.Clock()

    held = set()
    flying = False
    sync_after = 0.0  # takeoff and landing take a few seconds to show in the state
    speed = SPEEDS[pygame.K_2]
    show_controls = True
    message, message_until = "", 0.0

    running = True
    while running and rclpy.ok():
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.WINDOWFOCUSLOST:
                held.clear()  # otherwise a key held while alt-tabbing stays "held"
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
            # sending every frame also keeps the Tello from auto-landing
            def axis(pos, neg):
                return ((pos in held) - (neg in held)) * speed
            node.send_rc(axis(pygame.K_d, pygame.K_a), axis(pygame.K_w, pygame.K_s),
                         axis(pygame.K_UP, pygame.K_DOWN), axis(pygame.K_RIGHT, pygame.K_LEFT))

        screen.fill((24, 24, 28))
        battery = node.battery_
        state = ('AUTO' if node.nav_active() else 'FLYING') if flying else 'LANDED'
        status = f"Battery {'--' if battery is None else battery}%   {state}   speed {speed}"
        low = battery is not None and battery < 20
        screen.blit(font.render(status, True, (255, 80, 60) if low else (255, 255, 0)), (16, 14))
        if node.video_ is not None:
            secs = int(time.time() - node.video_start_)
            rec = f"REC {secs // 60:02d}:{secs % 60:02d}"
            screen.blit(font.render(rec, True, (255, 60, 60)), (420, 14))
        if time.time() < message_until:
            screen.blit(font.render(message, True, (255, 255, 255)), (16, 44))
        if show_controls:
            for i, (keys, action) in enumerate(CONTROLS):
                y = 84 + i * 26
                screen.blit(font.render(keys, True, (255, 220, 80)), (16, y))
                screen.blit(font.render(action, True, (230, 230, 230)), (150, y))
        else:
            screen.blit(font.render("H for controls", True, (140, 140, 140)), (16, 84))
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    return flying


def main(args=None):
    rclpy.init(args=args)
    node = KeyboardTeleop()

    # pygame needs the main thread, so ROS callbacks spin in the background
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spinner = threading.Thread(target=executor.spin, daemon=True)
    spinner.start()

    flying = False
    try:
        flying = run(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.stop_video()
        node.cancel_nav()
        if flying:
            node.send("land")
            node.command_pub_.wait_for_all_acked(Duration(seconds=2))
        # stop spinning before tearing down, or the process aborts on exit
        executor.shutdown()
        spinner.join(timeout=2)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
