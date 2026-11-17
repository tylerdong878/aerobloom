"""Renders sim frames in a child process.

moderngl holds the GIL while it waits on the GPU, so rendering in a thread stalls the
flight loop for most of every frame. The parent sends drone snapshots over stdin; frames
come back through shared memory, double-buffered so the parent can copy one while the
next is drawn.
"""
import os
import pickle
import struct
import sys
from multiprocessing import shared_memory

import cv2
import numpy as np

from . import hud

DOWN_RES = (320, 240)  # real downward camera: grey, IR-sensitive


def send(stream, obj):
    data = pickle.dumps(obj)
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def recv(stream):
    head = stream.read(4)
    if len(head) < 4:
        return None
    (n,) = struct.unpack("<I", head)
    return pickle.loads(stream.read(n))


def make_renderer(w, h):
    if os.environ.get("TELLO_SIM_RENDER", "gpu") != "basic":
        try:
            from .render_gl import GLRenderer
            r = GLRenderer(w, h)
            print(f"sim: GPU renderer ({r.gpu})")
            return r
        except Exception as e:
            print(f"sim: GPU renderer unavailable ({e}), using basic renderer")
    from .render_cv import CVRenderer
    return CVRenderer(960, 720)


def render(renderer, s):
    img = renderer.render(s, s["fpv"])
    if s["down"]:
        h, w = img.shape[:2]
        grey = cv2.cvtColor(cv2.resize(img, DOWN_RES, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
        img = cv2.resize(cv2.cvtColor(grey, cv2.COLOR_GRAY2RGB), (w, h), interpolation=cv2.INTER_LINEAR)
    if os.environ.get("TELLO_SIM_HUD", "1") != "0":
        view = "downward camera" if s["down"] else "first person" if s["fpv"] else "chase cam"
        hud.draw(img, s, f"SIMULATOR ({view}, {renderer.name})")
    return img


def main():
    w, h = int(sys.argv[-2]), int(sys.argv[-1])
    inp, out = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # stdout carries frames, prints go to the terminal
    renderer = make_renderer(w, h)
    shape = (renderer.h, renderer.w, 3)
    shm = shared_memory.SharedMemory(create=True, size=2 * int(np.prod(shape)))
    slots = np.ndarray((2, *shape), np.uint8, shm.buf)
    try:
        send(out, (shm.name, shape))
        slot = 0
        while (s := recv(inp)) is not None:
            slots[slot] = render(renderer, s)
            send(out, slot)
            slot ^= 1
    except (BrokenPipeError, EOFError, KeyboardInterrupt):
        pass  # the parent closed, or Ctrl-C reached the whole process group
    finally:
        del slots
        shm.close()
        shm.unlink()


if __name__ == "__main__":
    main()
