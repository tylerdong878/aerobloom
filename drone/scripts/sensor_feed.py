"""Live sensor readout in the terminal, no takeoff. Ctrl+C to quit.

python scripts/sensor_feed.py          # print only
python scripts/sensor_feed.py --csv    # also log to drone/media/<time>.csv
"""
import os
if os.environ.get("TELLO_SIM"):
    from sim import SimTello as Tello  # fake drone, see sim/ at repo root
else:
    from djitellopy import Tello
import csv
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

FIELDS = ["pitch", "roll", "yaw", "vgx", "vgy", "vgz", "agx", "agy", "agz",
          "h", "tof", "baro", "bat", "templ", "temph", "time"]
HZ = 10  # the Tello sends state about 10 times a second
MEDIA = Path(__file__).resolve().parent.parent / "media"

Tello.LOGGER.setLevel(logging.WARNING)
tello = Tello()
tello.connect()

log = None
if "--csv" in sys.argv:
    MEDIA.mkdir(exist_ok=True)
    path = MEDIA / f"{datetime.now():%Y%m%d-%H%M%S}.csv"
    f = open(path, "w", newline="")
    log = csv.writer(f)
    log.writerow(["t"] + FIELDS)
    print("logging to", path)

start = time.time()
shown = 0
try:
    while True:
        st = tello.get_current_state()
        g = lambda k: st.get(k, "-")
        a = lambda k: f"{st[k]:.0f}" if k in st else "-"
        lines = [
            f"height {g('h')} cm   ToF {g('tof')} cm   baro {g('baro')} m",
            f"pitch {g('pitch')}   roll {g('roll')}   yaw {g('yaw')}",
            f"speed x {g('vgx')}  y {g('vgy')}  z {g('vgz')} dm/s",
            f"accel x {a('agx')}  y {a('agy')}  z {a('agz')} mg",
            f"battery {g('bat')}%   temp {g('templ')}-{g('temph')} C   motors {g('time')} s",
        ]
        # redraw the block in place
        print(f"\033[{shown}F" if shown else "", end="")
        print("\n".join(f"\033[2K{line}" for line in lines))
        shown = len(lines)
        if log:
            log.writerow([f"{time.time() - start:.3f}"] + [st.get(k, "") for k in FIELDS])
        time.sleep(1 / HZ)
except KeyboardInterrupt:
    print()
finally:
    if log:
        f.close()
        print("saved", path)
