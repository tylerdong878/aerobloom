"""Save where a tag is on the map, from where the drone is now.

    ros2 run aerobloom_navigation tag save 1      # while the drone looks at tag 1
    ros2 run aerobloom_navigation tag list

The drone has to be localized some other way first (start_at, 2D Pose Estimate or other
tags): the localizer ignores the tag while it's being saved. Looks at it for up to 20 s,
from within 3 m, and writes the average to the map's tag_poses.yaml (the old file is kept
as tag_poses.yaml.bak). Restart navigation.launch.py to use it.
"""
import math
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import rclpy
import yaml
from aerobloom_interfaces.msg import TagDetections
from rcl_interfaces.msg import Parameter as ParameterMsg
from rcl_interfaces.msg import ParameterType, ParameterValue
from rcl_interfaces.srv import GetParameters, SetParameters
from rclpy.time import Time
from rclpy.utilities import remove_ros_args
from tf2_ros import Buffer, TransformListener

from aerobloom_navigation.localizer import from_pose, from_transform, lookup


def call(node, client, request):
    if not client.wait_for_service(timeout_sec=5.0):
        return None
    future = client.call_async(request)
    rclpy.spin_until_future_complete(node, future, timeout_sec=5.0)
    return future.result()


def map_file(node):
    res = call(node, node.create_client(GetParameters, "navigator/get_parameters"),
               GetParameters.Request(names=["maps_dir", "map_name"]))
    if res is None:
        sys.exit("navigator is not running (start navigation.launch.py)")
    maps_dir, name = (v.string_value for v in res.values)
    return Path(maps_dir) / name / "tag_poses.yaml"


def ignore(node, ids):
    value = ParameterValue(type=ParameterType.PARAMETER_INTEGER_ARRAY, integer_array_value=ids)
    call(node, node.create_client(SetParameters, "localizer/set_parameters"),
         SetParameters.Request(parameters=[ParameterMsg(name="ignore_tags", value=value)]))


def quaternion(r):
    w = math.sqrt(max(0.0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    x = math.copysign(math.sqrt(max(0.0, 1 + r[0, 0] - r[1, 1] - r[2, 2])) / 2, r[2, 1] - r[1, 2])
    y = math.copysign(math.sqrt(max(0.0, 1 - r[0, 0] + r[1, 1] - r[2, 2])) / 2, r[0, 2] - r[2, 0])
    z = math.copysign(math.sqrt(max(0.0, 1 - r[0, 0] - r[1, 1] + r[2, 2])) / 2, r[1, 0] - r[0, 1])
    return np.array([x, y, z, w])


def save(node, tid):
    path = map_file(node)
    tf = Buffer()
    listener = TransformListener(tf, node)  # noqa: F841
    seen, why = [], {}

    def callback(msg):
        for t in msg.tags:
            p = t.pose.position
            if t.id != tid:
                continue
            if math.dist((p.x, p.y, p.z), (0, 0, 0)) > 3.0:
                why["further than 3 m"] = why.get("further than 3 m", 0) + 1
                continue
            cam = lookup(tf, "map", msg.header.frame_id, Time.from_msg(msg.header.stamp))
            if cam is None:
                why["no pose for the drone when it saw it (is navigation.launch.py localized?)"] = 1
                continue
            seen.append(from_transform(cam.transform) @ from_pose(t.pose))

    node.create_subscription(TagDetections, "tags/detections", callback, 10)
    ignore(node, [tid])
    try:
        print(f"Looking at tag {tid} (hold the drone still, within 3 m)...")
        end = time.time() + 20
        while time.time() < end and len(seen) < 30:
            rclpy.spin_once(node, timeout_sec=0.1)
    finally:
        ignore(node, [-1])
    if len(seen) < 5:
        sys.exit(f"Saw tag {tid} only {len(seen)} times: get within 3 m, facing it, and try again"
                 + "".join(f"\n  {k}" for k in why))

    position = np.median([m[:3, 3] for m in seen], axis=0)
    quats = [quaternion(m[:3, :3]) for m in seen]
    quats = [q if np.dot(q, quats[0]) >= 0 else -q for q in quats]
    q = np.mean(quats, axis=0)
    q /= np.linalg.norm(q)
    spread = max(np.linalg.norm(m[:3, 3] - position) for m in seen)

    data = (yaml.safe_load(path.read_text()) if path.exists() else None) or {}
    tags = data.setdefault("tags", {}) or {}
    data["tags"] = tags
    old = tags.get(tid)
    tags[tid] = {"position": [round(float(v), 4) for v in position],
                 "orientation": [round(float(v), 5) for v in q]}
    if path.exists():
        shutil.copy(path, path.with_name("tag_poses.yaml.bak"))
    header = ("# Tag pose in map: position (m), orientation quaternion (x, y, z, w); the tag's z\n"
              "# axis points out of its face. From RTAB-Map landmarks via export_map, and tag save.\n")
    path.write_text(header + yaml.safe_dump(data, sort_keys=False, default_flow_style=None))
    moved = "" if old is None else f", {math.dist(old['position'], position):.2f} m from where it was"
    print(f"Saved tag {tid} at ({position[0]:.2f}, {position[1]:.2f}, {position[2]:.2f}) "
          f"from {len(seen)} sightings (within {spread:.2f} m of each other){moved}.\n"
          f"Restart navigation.launch.py to use it.")


def main():
    args = remove_ros_args(sys.argv)[1:]
    rclpy.init()
    node = rclpy.create_node("tag_cli")
    try:
        if len(args) == 2 and args[0] == "save" and args[1].isdigit():
            save(node, int(args[1]))
        elif args == ["list"]:
            path = map_file(node)
            tags = ((yaml.safe_load(path.read_text()) if path.exists() else None) or {}).get("tags") or {}
            for tid, pose in tags.items():
                print(f"tag {tid}: ({', '.join(f'{v:.2f}' for v in pose['position'])})")
            if not tags:
                print(f"No tags in {path}")
        else:
            sys.exit(__doc__)
    finally:
        node.destroy_node()
        rclpy.shutdown()
