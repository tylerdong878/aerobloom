"""Keyboard control for the Tello: OpenCV window, pynput for held keys.

Run inside the ros2-jazzy box. pip's opencv-python on Fedora hangs in
cv2.imshow once the video stream starts. H, Tab or the tab on the left shows the controls.
Photos and videos go to drone/media/.
"""
import os

# pynput on Wayland only sees keys typed into XWayland windows, so the OpenCV
# window has to be X11. Must be set before cv2 is imported.
os.environ.setdefault("GDK_BACKEND", "x11")
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
# Qt's HiDPI scaling doubles the window on 4K screens and rescales every frame
os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")
os.environ.setdefault("QT_AUTO_SCREEN_SCALE_FACTOR", "0")
os.environ.setdefault("QT_SCALE_FACTOR", "1")

if os.environ.get("TELLO_SIM"):
    from sim import SimTello as Tello
else:
    from djitellopy import Tello
from pynput import keyboard
import av
import csv
import cv2
import logging
import numpy as np
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

SPEEDS = {"1": 30, "2": 50, "3": 80}
FPS = 60 if os.environ.get("TELLO_SIM") else 30  # the Tello streams 30 fps
REC_FPS = 30
WINDOW = "Tello - H for controls"
MEDIA = Path(__file__).resolve().parent.parent / "media"
RELEASE_DEBOUNCE = 0.1
SIM = bool(os.environ.get("TELLO_SIM"))

CONTROLS = [
    ("T / L", "take off / land"),
    ("W A S D", "forward, left, back, right"),
    ("Up / Down", "climb / descend"),
    ("Left / Right", "rotate"),
    ("1 2 3", "speed: slow, normal, fast"),
    ("P", "photo"),
    ("V", "start / stop video"),
    ("B", "front / bottom camera"),
    ("I", "show / hide sensors"),
    ("G", "start / stop sensor log (CSV)"),
    ("H or Tab", "show / hide this"),
    ("Esc", "land and quit"),
    ("Backspace", "EMERGENCY motor stop"),
]
SIM_CONTROLS = [
    ("C", "first person / chase cam"),
    ("- / =", "narrower / wider view"),
    ("R", "reset to the landing pad"),
]

held = set()
released_at = {}
held_lock = threading.Lock()
presses = queue.Queue()
speed = SPEEDS["2"]
focused = True


def focus_checker():
    """Returns a function telling whether our window has focus. pynput hears keys typed
    into any window, and a stray Backspace in another app would cut the motors."""
    if sys.platform.startswith("linux"):
        try:
            from Xlib import X, display
            d = display.Display()
            root = d.screen().root
            active, net_name = d.intern_atom("_NET_ACTIVE_WINDOW"), d.intern_atom("_NET_WM_NAME")

            def check():
                prop = root.get_full_property(active, X.AnyPropertyType)
                if not prop or not prop.value[0]:
                    return False
                win = d.create_resource_object("window", prop.value[0])
                name = win.get_full_property(net_name, 0)
                name = name.value.decode(errors="ignore") if name else (win.get_wm_name() or "")
                return WINDOW in str(name)
            return check
        except Exception as e:
            print("can't check window focus, accepting keys from anywhere:", e)
    elif sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32

        def check():
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(user32.GetForegroundWindow(), buf, 256)
            return WINDOW in buf.value
        return check
    return lambda: True


def normalize(key):
    if isinstance(key, keyboard.KeyCode) and key.char:
        return key.char.lower()
    return key


def on_press(key):
    if not focused:
        return
    key = normalize(key)
    with held_lock:
        released_at.pop(key, None)
        if key not in held:
            presses.put(key)
        held.add(key)


def on_release(key):
    # X key repeat sends release+press pairs while a key is held
    with held_lock:
        released_at[normalize(key)] = time.time()


def settle_releases():
    now = time.time()
    with held_lock:
        for key, t in list(released_at.items()):
            if now - t > RELEASE_DEBOUNCE:
                held.discard(key)
                del released_at[key]


def axis(pos, neg):
    with held_lock:
        return ((pos in held) - (neg in held)) * speed


def media_path(ext):
    MEDIA.mkdir(exist_ok=True)
    return MEDIA / f"{datetime.now():%Y%m%d-%H%M%S}.{ext}"


class Recorder:
    """H.264 (libx264) via PyAV, encoded on a background thread so the window doesn't stall."""

    def __init__(self, path, w, h):
        self.out = av.open(str(path), "w")
        self.stream = self.out.add_stream("libx264", rate=REC_FPS)
        self.stream.width, self.stream.height, self.stream.pix_fmt = w, h, "yuv420p"
        self.stream.options = {"crf": "18", "preset": "veryfast"}
        self.frames = queue.Queue(maxsize=REC_FPS * 3)
        self.start, self.written = time.time(), 0
        self.error = None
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
            self.error = e
            print("video encoding failed:", e)
        finally:
            self.out.close()

    def write(self, bgr):
        # repeat or skip frames by wall clock so playback is real speed even if the loop runs slow
        due = int((time.time() - self.start) * REC_FPS) + 1
        if due <= self.written or not self.thread.is_alive():
            return
        frame = bgr.copy()
        for _ in range(due - self.written):
            try:
                self.frames.put_nowait(frame)
            except queue.Full:
                break
        self.written = due

    def release(self):
        try:
            self.frames.put(None, timeout=2)
        except queue.Full:
            pass
        self.thread.join(timeout=10)


def start_video(w, h):
    path = media_path("mp4")
    try:
        writer = Recorder(path, w, h)
    except Exception as e:
        print("could not start video:", e)
        return None, None
    print("recording:", path)
    return writer, time.time()


SENSOR_FIELDS = ["pitch", "roll", "yaw", "vgx", "vgy", "vgz", "agx", "agy", "agz",
                 "h", "tof", "baro", "bat", "templ", "temph", "time"]


def sensor_lines(st):
    g = lambda k: st.get(k, "-")
    a = lambda k: f"{st[k]:.0f}" if k in st else "-"
    return [
        ("height", f"{g('h')} cm"),
        ("ToF", f"{g('tof')} cm"),
        ("baro", f"{g('baro')} m"),
        ("p r y", f"{g('pitch')} {g('roll')} {g('yaw')}"),
        ("speed", f"{g('vgx')} {g('vgy')} {g('vgz')}"),
        ("accel", f"{a('agx')} {a('agy')} {a('agz')}"),
        ("temp", f"{g('templ')}-{g('temph')} C"),
        ("motors", f"{g('time')} s"),
    ]


def draw_sensors(img, st):
    k = img.shape[0] / 720
    w = img.shape[1] / k
    # the sim draws its minimap in the top right corner
    width, top = 175, 220 if SIM else 50
    x0 = w - width
    lines = sensor_lines(st)
    region = img[int(top * k):int((top + 12 + len(lines) * 18) * k), int(x0 * k):]
    region >>= 1
    for i, (label, value) in enumerate(lines):
        y = top + 20 + i * 18
        text(img, label, (x0 + 8, y), (80, 220, 255), 0.4)
        text(img, value, (x0 + 70, y), scale=0.4)


class SensorLog:
    def __init__(self):
        self.path = media_path("csv")
        self.file = open(self.path, "w", newline="")
        self.writer = csv.writer(self.file)
        self.writer.writerow(["t", "flying", "rc_lr", "rc_fb", "rc_ud", "rc_yaw"] + SENSOR_FIELDS)
        self.start = time.time()
        print("sensor log:", self.path)

    def write(self, st, flying, rc):
        self.writer.writerow([f"{time.time() - self.start:.3f}", int(flying), *rc] + [st.get(f, "") for f in SENSOR_FIELDS])

    def close(self):
        self.file.close()


def text(img, t, org, color=(255, 255, 255), scale=0.6, thick=1):
    """Positions and sizes are in 720p units and scale with the frame."""
    k = img.shape[0] / 720
    scale, thick, org = scale * k, max(1, round(thick * k)), (int(org[0] * k), int(org[1] * k))
    cv2.putText(img, t, (org[0] + 1, org[1] + 1), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, t, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


class ControlsDrawer:
    """Slide-out panel on the left edge; the tab handle stays visible when closed."""
    WIDTH, TAB_W, TAB_H = 330, 30, 150

    def __init__(self):
        self.rows = CONTROLS + ([("", "")] + [(k, a + " (sim)") for k, a in SIM_CONTROLS] if SIM else [])
        self.open = True
        self.pos = 1.0
        self.tab = (0, 0, 0, 0)
        self.label = None

    def toggle(self):
        self.open = not self.open

    def click(self, event, x, y, *_):
        x0, y0, x1, y1 = self.tab
        if event == cv2.EVENT_LBUTTONDOWN and x0 <= x <= x1 and y0 <= y <= y1:
            self.toggle()

    def draw(self, img):
        self.pos += ((1.0 if self.open else 0.0) - self.pos) * 0.35
        if abs(self.pos - round(self.pos)) < 0.01:
            self.pos = float(round(self.pos))
        k = img.shape[0] / 720
        px = lambda u: int(u * k)
        h = img.shape[0] / k
        top, bottom = 50, h - 95
        x0 = (self.pos - 1) * self.WIDTH
        right = x0 + self.WIDTH
        if right > 0:
            region = img[px(top):px(bottom), max(0, px(x0)):px(right)]
            region >>= 2
            cv2.line(img, (px(right), px(top)), (px(right), px(bottom)), (120, 120, 120), max(1, px(1)))
            text(img, "CONTROLS", (x0 + 16, top + 30), (80, 220, 255), 0.7, 2)
            for i, (key, action) in enumerate(self.rows):
                y = top + 60 + i * 24
                text(img, key, (x0 + 16, y), (80, 220, 255), 0.5)
                text(img, action, (x0 + 130, y), scale=0.5)

        if self.label is None or self.label.shape[0] != px(self.TAB_H):
            label = np.zeros((px(self.TAB_W), px(self.TAB_H), 3), np.uint8)
            cv2.putText(label, "CONTROLS  H", (px(12), px(21)), cv2.FONT_HERSHEY_SIMPLEX, 0.5 * k, (80, 220, 255),
                        max(1, round(k)), cv2.LINE_AA)
            self.label = cv2.rotate(label, cv2.ROTATE_90_COUNTERCLOCKWISE)
        ty, tx = px((top + bottom - self.TAB_H) / 2), max(0, px(right))
        tw, th = self.label.shape[1], self.label.shape[0]
        self.tab = (tx, ty, tx + tw, ty + th)
        handle = img[ty:ty + th, tx:tx + tw]
        handle >>= 2
        mask = self.label.max(axis=2) > 0
        handle[mask] = self.label[mask]
        cv2.rectangle(img, (tx, ty), (tx + tw, ty + th), (120, 120, 120), max(1, px(1)))
        cx, cy, a = tx + tw // 2, ty + px(14), px(5)
        arrow = [(cx + a, cy - a), (cx + a, cy + a), (cx - a, cy)] if self.open else [(cx - a, cy - a), (cx - a, cy + a), (cx + a, cy)]
        cv2.fillPoly(img, [np.array(arrow, np.int32)], (80, 220, 255), cv2.LINE_AA)


Tello.LOGGER.setLevel(logging.WARNING)  # djitellopy logs every rc command

tello = Tello()
tello.connect()
print("Battery:", tello.get_battery())

tello.streamon()
reader = tello.get_frame_read()

listener = keyboard.Listener(on_press=on_press, on_release=on_release)
listener.start()
is_focused = focus_checker()

flying = False
camera = Tello.CAMERA_FORWARD
bottom_supported = True
last_rc = None
video, video_start = None, 0.0
show_sensors = True
sensor_log = None
message, message_until = "", 0.0
drawer = ControlsDrawer()
cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
fh, fw = reader.frame.shape[:2]
cv2.resizeWindow(WINDOW, max(fw, 1440), max(fw, 1440) * fh // fw)
cv2.setMouseCallback(WINDOW, drawer.click)

try:
    running = True
    window_seen = False
    while running:
        loop_start = time.time()
        now_focused = is_focused()
        if focused and not now_focused:
            with held_lock:
                held.clear()
                released_at.clear()
        focused = now_focused
        while not presses.empty():
            key = presses.get()
            if key == keyboard.Key.esc:
                running = False
            elif key == "t" and not flying:
                # the 'ok' reply to takeoff often gets lost while streaming,
                # even though the drone took off
                try:
                    tello.takeoff()
                except Exception as e:
                    print("takeoff reply error (assuming airborne):", e)
                flying = True
                drawer.open = False
            elif key == "l" and flying:
                try:
                    tello.land()
                except Exception as e:
                    print("land reply error:", e)
                flying = False
            elif key == keyboard.Key.backspace:
                tello.emergency()
                flying = False
            elif key in ("h", keyboard.Key.tab):
                drawer.toggle()
            elif key in SPEEDS:
                speed = SPEEDS[key]
                message, message_until = f"Speed {speed}", time.time() + 1.5
            elif key == "p":
                path = media_path("jpg")
                cv2.imwrite(str(path), cv2.cvtColor(reader.frame, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 97])
                print("photo:", path)
                message, message_until = f"Saved {path.name}", time.time() + 2
            elif key == "v":
                if video is None:
                    video, video_start = start_video(fw, fh)
                else:
                    video.release()
                    video = None
                    print("video stopped")
                    message, message_until = "Video saved", time.time() + 2
            elif key == "i":
                show_sensors = not show_sensors
            elif key == "g":
                if sensor_log is None:
                    sensor_log = SensorLog()
                    message = "Logging sensors"
                else:
                    sensor_log.close()
                    message = f"Saved {sensor_log.path.name}"
                    sensor_log = None
                message_until = time.time() + 2
            elif key == "b" and not bottom_supported:
                message, message_until = "Bottom camera not supported on this Tello", time.time() + 1.5
            elif key == "b":
                new = Tello.CAMERA_DOWNWARD if camera == Tello.CAMERA_FORWARD else Tello.CAMERA_FORWARD
                try:
                    tello.set_video_direction(new)
                    camera = new
                    message = "Bottom camera" if camera == Tello.CAMERA_DOWNWARD else "Front camera"
                except Exception as e:
                    # non-EDU firmware answers 'unknown command: downvision'; each try blocks
                    # the loop (and the rc stream) through djitellopy's retries, so don't retry
                    print("camera switch failed:", e)
                    bottom_supported = False
                    message = "Bottom camera not supported on this Tello"
                message_until = time.time() + 1.5
            elif SIM and key == "c":
                message, message_until = ("First person" if tello.toggle_view() else "Chase cam"), time.time() + 1.5
            elif SIM and key in ("-", "=", "+"):
                message, message_until = f"FOV {tello.change_fov(-5 if key == '-' else 5):.0f}", time.time() + 1.5
            elif SIM and key == "r":
                tello.reset()
                flying = False
                message, message_until = "Reset", time.time() + 1.5

        settle_releases()
        if flying:
            # sending every frame also keeps the Tello from auto-landing
            rc = (axis("d", "a"), axis("w", "s"), axis(keyboard.Key.up, keyboard.Key.down),
                  axis(keyboard.Key.right, keyboard.Key.left))
            if rc != last_rc:
                print("rc", *rc)
                last_rc = rc
            tello.send_rc_control(*rc)

        frame = cv2.cvtColor(reader.frame, cv2.COLOR_RGB2BGR)
        if frame.shape[:2] != (fh, fw):
            # keeps the window and any recording the same size across camera switches
            frame = cv2.resize(frame, (fw, fh), interpolation=cv2.INTER_LINEAR)
        if video is not None:
            video.write(frame)

        state = tello.get_current_state()
        if sensor_log is not None:
            sensor_log.write(state, flying, last_rc if flying and last_rc else (0, 0, 0, 0))
        if show_sensors:
            draw_sensors(frame, state)
        drawer.draw(frame)
        battery = tello.get_battery()
        color = (0, 255, 255) if battery >= 20 else (60, 80, 255)
        text(frame, f"Battery {battery}%   {'FLYING' if flying else 'LANDED'}   speed {speed}", (10, 30), color, 0.7, 2)
        if video is not None:
            secs = int(time.time() - video_start)
            k = frame.shape[0] / 720
            cv2.circle(frame, (int(470 * k), int(23 * k)), int(8 * k), (0, 0, 255), -1)
            text(frame, f"REC {secs // 60:02d}:{secs % 60:02d}", (485, 30), (60, 60, 255), 0.7, 2)
        if sensor_log is not None:
            text(frame, "LOG", (630, 30), (80, 220, 255), 0.7, 2)
        if time.time() < message_until:
            text(frame, message, (frame.shape[1] * 360 // frame.shape[0] - 80, 80), scale=0.8, thick=2)
        cv2.imshow(WINDOW, frame)

        cv2.waitKey(max(1, int((loop_start + 1 / FPS - time.time()) * 1000)))
        # the window can take a few frames to map, so only quit once it has been seen
        visible = cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) >= 1
        if visible:
            window_seen = True
        elif window_seen:
            running = False
finally:
    if sensor_log is not None:
        sensor_log.close()
        print("sensor log saved")
    if video is not None:
        video.release()
        print("video saved")
    if flying:
        try:
            tello.land()
        except Exception as e:
            print("land reply error:", e)
    if camera != Tello.CAMERA_FORWARD:
        try:
            tello.set_video_direction(Tello.CAMERA_FORWARD)
        except Exception:
            pass
    listener.stop()
    tello.streamoff()
    cv2.destroyAllWindows()
