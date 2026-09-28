"""Keyboard control for the Tello, OpenCV window + pynput for held keys.

Run inside the ros2-jazzy box (Ubuntu's OpenCV). pip's opencv-python on Fedora
hangs in cv2.imshow once the video stream starts.

T          takeoff
L          land
W / S      forward / back
A / D      left / right
Up / Down  up / down
Left / Right  rotate left / right
Esc        land and quit
Backspace  EMERGENCY: cut motors (drone drops)
"""
import os

# pynput on Wayland only sees keys typed into XWayland windows, so force the
# OpenCV window onto X11. Must be set before cv2 is imported.
os.environ.setdefault("GDK_BACKEND", "x11")
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from djitellopy import Tello
from pynput import keyboard
import cv2
import logging
import queue
import threading

SPEED = 50  # 0-100
WINDOW = "Tello - T takeoff, L land, Esc quit"

held = set()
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
        if key not in held:
            presses.put(key)
        held.add(key)


def on_release(key):
    with held_lock:
        held.discard(normalize(key))


def axis(pos, neg):
    with held_lock:
        return ((pos in held) - (neg in held)) * SPEED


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

try:
    running = True
    while running:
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

        # held keys -> velocities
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
        status = f"Battery: {tello.get_battery()}%   {'FLYING' if flying else 'LANDED'}"
        cv2.putText(frame, status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
        cv2.imshow(WINDOW, frame)
        cv2.waitKey(50)  # ~20 fps; keys come from pynput, not waitKey

        # closing the window quits too
        if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
            running = False
finally:
    if flying:
        try:
            tello.land()
        except Exception as e:
            print("land reply error:", e)
    listener.stop()
    tello.streamoff()
    cv2.destroyAllWindows()
