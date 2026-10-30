"""Export a VSLAM map to the formats ROS 2 navigation loads.

    ros2 run aerobloom_perception export_map greenhouse

Run it after stopping vslam.launch.py: RTAB-Map only finishes writing the
database on shutdown. Writes next to maps/<name>/rtabmap.db:

    map.yaml, map.pgm   2D occupancy grid for nav2_map_server
    map_octomap.bt      3D OctoMap, for planning in the air
    map_obstacles.ply   occupied voxel centres (what the navigator plans around)
    map_free.ply        voxels seen to be empty, when the map was built with ray tracing
    map_cloud.ply       coloured point cloud
    tag_poses.yaml      AprilTag landmarks, when the map was built with marker detection

map_octomap.ply from rtabmap-export mixes free voxels (white) in with the occupied ones,
so use map_obstacles.ply / map_free.ply for anything that needs to tell them apart.
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import rclpy
import yaml
from ament_index_python.packages import get_package_prefix
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.utilities import remove_ros_args
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2

# Resolves into src/ because the workspace is built with --symlink-install
MAPS_DIR = Path(__file__).resolve().parents[3] / "maps"

# The throwaway RTAB-Map below must not publish into a live session
PRIVATE_DOMAIN = "97"


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", help="map name, as given to vslam.launch.py map:=")
    parser.add_argument("--maps-dir", default=str(MAPS_DIR))
    parser.add_argument("--max-range", type=float, default=8.0,
                        help="ignore depth beyond this for the 3D exports (m)")
    args = parser.parse_args(remove_ros_args(sys.argv)[1:])

    out = Path(args.maps_dir) / args.name
    db = out / "rtabmap.db"
    if not db.exists():
        sys.exit(f"No map at {db}")

    with tempfile.TemporaryDirectory() as tmp:
        # Work on a copy so nothing here can modify the map itself
        copy = Path(tmp) / "rtabmap.db"
        shutil.copy2(db, copy)
        export_3d(copy, out, args.max_range)
        export_tags(copy, out, Path(tmp))
        export_grid(copy, out)

    for f in ("map.yaml", "map.pgm", "map_octomap.bt", "map_obstacles.ply", "map_free.ply",
              "map_cloud.ply", "tag_poses.yaml"):
        print(f"{'ok' if (out / f).exists() else 'MISSING':8}{out / f}")


def export_3d(db, out, max_range):
    print("Exporting point cloud and OctoMap...")
    run(["rtabmap-export", "--cloud", "--octomap", "--max_range", str(max_range),
         "--output", "map", "--output_dir", str(out), str(db)])


def export_tags(db, out, tmp):
    """Landmark poses to YAML. RTAB-Map stores tag N as landmark -N."""
    run(["rtabmap-export", "--poses_landmark", "--output", "tags", "--output_dir", str(tmp),
         str(db)])
    tags = {}
    for line in (tmp / "tags_landmark_poses.txt").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        _, x, y, z, qx, qy, qz, qw, lid = line.split()
        tags[-int(float(lid))] = {"position": [round(float(v), 4) for v in (x, y, z)],
                                  "orientation": [round(float(v), 5) for v in (qx, qy, qz, qw)]}
    if tags:
        (out / "tag_poses.yaml").write_text(
            "# Tag pose in map: position (m), orientation quaternion (x, y, z, w); the tag's z\n"
            "# axis points out of its face. From RTAB-Map landmarks via export_map.\n"
            + yaml.safe_dump({"tags": dict(sorted(tags.items()))}, sort_keys=False))


def export_grid(db, out):
    """Load the map in localization mode and have it publish its maps: /map is saved with
    nav2's map_saver, the occupied and free voxel clouds as PLY."""
    print("Exporting 2D occupancy grid and obstacle voxels...")
    os.environ["ROS_DOMAIN_ID"] = PRIVATE_DOMAIN
    env = dict(os.environ)
    rtabmap = subprocess.Popen(
        [str(Path(get_package_prefix("rtabmap_slam")) / "lib" / "rtabmap_slam" / "rtabmap"),
         "--ros-args", "-r", "__ns:=/rtabmap",
         "-p", f"database_path:={db}",
         "-p", "subscribe_depth:=false", "-p", "subscribe_rgb:=false", "-p", "odom_frame_id:=odom",
         # RTAB-Map's own parameters are strings
         "-p", "Mem/IncrementalMemory:='false'", "-p", "Mem/InitWMWithAllNodes:='true'"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # RTAB-Map only builds maps that something is subscribed to, so subscribe first
    rclpy.init()
    node = rclpy.create_node("export_map")
    clouds = {}
    latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                         reliability=ReliabilityPolicy.RELIABLE)
    for topic, name in (("/rtabmap/octomap_occupied_space", "map_obstacles.ply"),
                        ("/rtabmap/octomap_empty_space", "map_free.ply")):
        node.create_subscription(PointCloud2, topic,
                                 lambda m, name=name: clouds.__setitem__(name, m), latched)
    saver = subprocess.Popen(
        ["ros2", "run", "nav2_map_server", "map_saver_cli", "-t", "/rtabmap/map",
         "-f", str(out / "map"),
         "--ros-args", "-p", "map_subscribe_transient_local:=true",
         "-p", "save_map_timeout:=60.0"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        time.sleep(2.0)
        run(["ros2", "service", "call", "/rtabmap/rtabmap/publish_map",
             "rtabmap_msgs/srv/PublishMap",
             "{global_map: true, optimized: true, graph_only: false}"], env=env)
        deadline = time.monotonic() + 90
        while (saver.poll() is None or len(clouds) < 2) and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.2)
        if saver.poll() is None:
            sys.exit("map_saver_cli timed out")
        if saver.returncode != 0:
            sys.exit(f"map_saver_cli failed:\n{saver.stdout.read()[-2000:]}")
        for name, msg in clouds.items():
            pts = point_cloud2.read_points_numpy(msg, field_names=("x", "y", "z"))
            if len(pts):
                write_ply(out / name, pts)
    finally:
        node.destroy_node()
        rclpy.shutdown()
        for proc in (saver, rtabmap):
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()


def write_ply(path, pts):
    pts = np.ascontiguousarray(pts, dtype="<f4")
    header = (f"ply\nformat binary_little_endian 1.0\nelement vertex {len(pts)}\n"
              "property float x\nproperty float y\nproperty float z\nend_header\n")
    with open(path, "wb") as f:
        f.write(header.encode())
        f.write(pts.tobytes())


def run(cmd, env=None):
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        sys.exit(f"{cmd[0]} failed:\n{(result.stdout + result.stderr)[-2000:]}")


if __name__ == "__main__":
    main()
