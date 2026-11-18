#!/bin/bash
# Sets up the drone Python env inside the ros2-jazzy distrobox (Ubuntu 24.04 + ROS 2 Jazzy).
# Run from inside the box:  bash setup_box.sh
#
# Two Pythons get set up:
#   .venv-ros       for scripts/ (and the sim)
#   /usr/bin/python3 for the ros2_ws nodes, which run with the system interpreter, not the venv
#
# OpenCV and numpy come from apt so they match what ROS is built against.
# pip's opencv-python/numpy 2 break cv_bridge, and cv2.imshow from pip hangs alongside PyAV.
set -euo pipefail
cd "$(dirname "$0")"

# python3-evdev: pynput needs evdev, and pip would build it from source (needs kernel headers + gcc)
# python3-pip, python3-av: for the ros2_ws nodes (system Python has no pip by default)
sudo apt-get install -y python3-venv python3-pip python3-opencv python3-numpy python3-evdev python3-av \
  libegl1  # libegl1: GPU rendering in the sim

# djitellopy for the ros2_ws nodes. It has no apt package or rosdep key; --no-deps for the same reason as below
/usr/bin/python3 -m pip install -q --user --break-system-packages --no-deps "djitellopy==2.5.0"

python3 -m venv --system-site-packages .venv-ros
.venv-ros/bin/pip install -q --upgrade pip
# --no-deps so djitellopy doesn't pull in pip opencv-python/numpy
.venv-ros/bin/pip install -q --no-deps "djitellopy>=2.5.0"
.venv-ros/bin/pip install -q av pillow "pygame-ce>=2.5.8" pynput moderngl uv
# simulator from ../sim (editable, for `import sim`); --no-deps for the same reason as above
.venv-ros/bin/pip install -q --no-deps -e ../sim

touch .venv-ros/COLCON_IGNORE

set +u  # ROS setup.bash uses unset vars
source /opt/ros/jazzy/setup.bash
/usr/bin/python3 -c "import cv2, numpy, djitellopy, av, rclpy, cv_bridge"
.venv-ros/bin/python -c "import cv2, numpy, djitellopy, pygame, pynput, sim, rclpy, cv_bridge"
echo "Done. Activate with: source .venv-ros/bin/activate"
