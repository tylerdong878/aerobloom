"""Export a VSLAM map to the formats ROS 2 navigation loads.

    ros2 run aerobloom_perception export_map greenhouse

Run it after stopping vslam.launch.py: RTAB-Map only finishes writing the
database on shutdown. Writes next to maps/<name>/rtabmap.db:

    map.yaml, map.pgm   2D occupancy grid for nav2_map_server
    map_octomap.bt      3D OctoMap, for planning in the air
    map_cloud.ply       coloured point cloud
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from ament_index_python.packages import get_package_prefix
from rclpy.utilities import remove_ros_args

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
        export_grid(copy, out / "map")

    for f in ("map.yaml", "map.pgm", "map_octomap.bt", "map_cloud.ply"):
        print(f"{'ok' if (out / f).exists() else 'MISSING':8}{out / f}")


def export_3d(db, out, max_range):
    print("Exporting point cloud and OctoMap...")
    run(["rtabmap-export", "--cloud", "--octomap", "--max_range", str(max_range),
         "--output", "map", "--output_dir", str(out), str(db)])


def export_grid(db, prefix):
    """Load the map in localization mode, have it publish /map, and save that with nav2."""
    print("Exporting 2D occupancy grid...")
    env = dict(os.environ, ROS_DOMAIN_ID=PRIVATE_DOMAIN)
    rtabmap = subprocess.Popen(
        [str(Path(get_package_prefix("rtabmap_slam")) / "lib" / "rtabmap_slam" / "rtabmap"),
         "--ros-args", "-r", "__ns:=/rtabmap",
         "-p", f"database_path:={db}",
         "-p", "subscribe_depth:=false", "-p", "subscribe_rgb:=false", "-p", "odom_frame_id:=odom",
         # RTAB-Map's own parameters are strings
         "-p", "Mem/IncrementalMemory:='false'", "-p", "Mem/InitWMWithAllNodes:='true'"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # RTAB-Map only builds /map when something is subscribed, so the saver goes first
    saver = subprocess.Popen(
        ["ros2", "run", "nav2_map_server", "map_saver_cli", "-t", "/rtabmap/map", "-f", str(prefix),
         "--ros-args", "-p", "map_subscribe_transient_local:=true", "-p", "save_map_timeout:=60.0"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        run(["ros2", "service", "call", "/rtabmap/rtabmap/publish_map", "rtabmap_msgs/srv/PublishMap",
             "{global_map: true, optimized: true, graph_only: false}"], env=env)
        output, _ = saver.communicate(timeout=90)
        if saver.returncode != 0:
            sys.exit(f"map_saver_cli failed:\n{output[-2000:]}")
    finally:
        for proc in (saver, rtabmap):
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()


def run(cmd, env=None):
    result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        sys.exit(f"{cmd[0]} failed:\n{(result.stdout + result.stderr)[-2000:]}")


if __name__ == "__main__":
    main()
