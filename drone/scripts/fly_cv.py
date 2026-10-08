"""Keyboard control for the Tello, OpenCV window + pynput for held keys.

Run inside the ros2-jazzy box (Ubuntu's OpenCV). pip's opencv-python on Fedora
hangs in cv2.imshow once the video stream starts.

T          takeoff
L          land
W / S      forward / back
A / D      left / right
Up / Down  up / down
Left / Right  rotate left / right
P          take photo
V          start / stop video
Esc        land and quit
Backspace  EMERGENCY: cut motors (drone drops)

Photos and videos are saved to drone/media/.
"""
import os

# pynput on Wayland only sees keys typed into XWayland windows, so force the
# OpenCV window onto X11. Must be set before cv2 is imported.
os.environ.setdefault("GDK_BACKEND", "x11")
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

if os.environ.get("TELLO_SIM"):
    from sim import SimTello as Tello  # fake drone, see sim/ at repo root
else:
    from djitellopy import Tello
from pynput import keyboard
import cv2
import logging
import queue
import threading
import time
from datetime import datetime
from pathlib import Path

SPEED = 50  # 0-100
FPS = 20
WINDOW = "Tello - T takeoff, L land, P photo, V video, Esc quit"
MEDIA = Path(__file__).resolve().parent.parent / "media"

RELEASE_DEBOUNCE = 0.1  # s

held = set()
released_at = {}  # key -> time of release, not yet final
held_lock = threading.Lock()
presses = queue.Queue()  # one-shot keys, handled in the main loop


def normalize(key):
    # letters -> lowercase char, special keys -> Key.xxx
    if isinstance(key, keyboard.KeyCode) and key.char:
        return key.char.lower()
    return key


def on_press(key):
    key = normalize(key)
    with held_lock:
        released_at.pop(key, None)
        if key not in held:
            presses.put(key)
        held.add(key)


def on_release(key):
    # X key repeat sends release+press pairs while a key is held, so only
    # count it as released once it stays up for RELEASE_DEBOUNCE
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
        return ((pos in held) - (neg in held)) * SPEED


def media_path(ext):
    MEDIA.mkdir(exist_ok=True)
    return MEDIA / f"{datetime.now():%Y%m%d-%H%M%S}.{ext}"


def start_video(frame):
    path = media_path("mp4")
    h, w = frame.shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (w, h))
    if not writer.isOpened():
        print("could not start video:", path)
        return None, None
    print("recording:", path)
    return writer, time.time()


# djitellopy logs every rc command; we print our own when it changes
Tello.LOGGER.setLevel(logging.WARNING)

tello = Tello()
tello.connect()
print("Battery:", tello.get_battery())

tello.streamon()
reader = tello.get_frame_read()

listener = keyboard.Listener(on_press=on_press, on_release=on_release)
listener.start()

flying = False
last_rc = None
video = None        # cv2.VideoWriter while recording
video_start = 0.0
message, message_until = "", 0.0  # short on-screen notice

try:
    running = True
    while running:
        loop_start = time.time()
        while not presses.empty():
            key = presses.get()
            if key == keyboard.Key.esc:
                running = False
            elif key == "t" and not flying:
                # the 'ok' reply to takeoff often gets lost while streaming,
                # even though the drone took off, so treat it as flying anyway
                try:
                    tello.takeoff()
                except Exception as e:
                    print("takeoff reply error (assuming airborne):", e)
                flying = True
            elif key == "l" and flying:
                try:
                    tello.land()
                except Exception as e:
                    print("land reply error:", e)
                flying = False
            elif key == keyboard.Key.backspace:
                tello.emergency()
                flying = False
            elif key == "p":
                path = media_path("jpg")
                cv2.imwrite(str(path), cv2.cvtColor(reader.frame, cv2.COLOR_RGB2BGR))
                print("photo:", path)
                message, message_until = f"Saved {path.name}", time.time() + 2
            elif key == "v":
                if video is None:
                    video, video_start = start_video(reader.frame)
                else:
                    video.release()
                    video = None
                    print("video stopped")
                    message, message_until = "Video saved", time.time() + 2

        # held keys -> velocities
        settle_releases()
        left_right = axis("d", "a")
        forward_back = axis("w", "s")
        up_down = axis(keyboard.Key.up, keyboard.Key.down)
        yaw = axis(keyboard.Key.right, keyboard.Key.left)

        # sending every frame also keeps the Tello from auto-landing
        if flying:
            rc = (left_right, forward_back, up_down, yaw)
            if rc != last_rc:
                print("rc", *rc)
                last_rc = rc
            tello.send_rc_control(*rc)

        frame = cv2.cvtColor(reader.frame, cv2.COLOR_RGB2BGR)
        if video is not None:
            video.write(frame)  # recorded without the on-screen text

        status = f"Battery: {tello.get_battery()}%   {'FLYING' if flying else 'LANDED'}"
        cv2.putText(frame, status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
        if video is not None:
            secs = int(time.time() - video_start)
            cv2.circle(frame, (20, 60), 8, (0, 0, 255), -1)
            cv2.putText(frame, f"REC {secs // 60:02d}:{secs % 60:02d}", (35, 67),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        if time.time() < message_until:
            cv2.putText(frame, message, (10, 100), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imshow(WINDOW, frame)

        # hold a steady FPS so recorded video plays at real speed
        wait = loop_start + 1 / FPS - time.time()
        cv2.waitKey(max(1, int(wait * 1000)))  # keys come from pynput, not waitKey

        # closing the window quits too
        if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
            running = False
finally:
    if video is not None:
        video.release()
        print("video saved")
    if flying:
        try:
            tello.land()
        except Exception as e:
            print("land reply error:", e)
    listener.stop()
    tello.streamoff()
    cv2.destroyAllWindows()
