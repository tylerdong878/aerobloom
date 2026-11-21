"""Write the sim garden as a drone map folder, like the ones export_map makes from RTAB-Map.

    python -m sim.export_map drone/ros2_ws/maps/sim_garden

The drone's navigator and inspector then plan and fly on it as on a real map:
    map_obstacles.ply   occupied 5 cm voxels (every part of the garden, plus the ground)
    map_cloud.ply       the same points, coloured, for RViz
    tag_poses.yaml      each tag's centre and orientation, z out of its face
    waypoints.yaml      `home` over the landing pad; written once, so saved waypoints stay
"""
import math
import sys
from pathlib import Path

import numpy as np

from . import world

RES = 0.05
GROUND = (-11.0, 11.0, -10.0, 13.5)
GROUND_COLOR = (90, 140, 70)
PATH_COLOR = (190, 170, 130)
HOME = {"x": 0.0, "y": 0.0, "z": 0.8, "yaw": round(math.pi / 2, 3)}  # over the pad, facing +y


def _bounds(shape, pos, size, yaw, pitch):
    x, y, z = pos
    sx, sy, sz = size
    if shape == "blade":
        # base at pos, `length` along yaw tilted up by pitch, `width` across
        width, length = sx, sy
        a, p = math.radians(yaw), math.radians(pitch)
        tip = (x - math.sin(a) * math.cos(p) * length, y + math.cos(a) * math.cos(p) * length,
               z + math.sin(p) * length)
        lo = np.minimum(pos, tip) - width / 2
        hi = np.maximum(pos, tip) + width / 2
        return lo, hi
    c, s = abs(math.cos(math.radians(yaw))), abs(math.sin(math.radians(yaw)))
    hx, hy = (c * sx + s * sy) / 2, (s * sx + c * sy) / 2
    return np.array([x - hx, y - hy, z]), np.array([x + hx, y + hy, z + sz])


def obstacles():
    """(points, colours): voxel centres of every part except grass, then the ground."""
    voxels = {}
    for shape, pos, size, color, yaw, _, pitch in world.PARTS:
        if shape == "blade" and pos[2] < 0.05:
            continue  # grass: the planner keeps above it anyway
        lo, hi = _bounds(shape, pos, size, yaw, pitch)
        i0, i1 = np.floor(lo / RES).astype(int), np.floor(hi / RES).astype(int)
        grid = np.mgrid[i0[0]:i1[0] + 1, i0[1]:i1[1] + 1, i0[2]:i1[2] + 1].reshape(3, -1).T
        for key in map(tuple, grid):
            voxels.setdefault(key, color)
    keys = np.array(list(voxels), float)
    pts = (keys + 0.5) * RES
    cols = np.array(list(voxels.values()), np.uint8)

    x0, x1, y0, y1 = GROUND
    gx, gy = np.meshgrid(np.arange(x0, x1, 0.1), np.arange(y0, y1, 0.1))
    ground = np.c_[gx.ravel(), gy.ravel(), np.zeros(gx.size)]
    gcols = np.tile(np.array(GROUND_COLOR, np.uint8), (len(ground), 1))
    for i, (px, py, _) in enumerate(ground):
        if world._near_path(px, py, 0.35):
            gcols[i] = PATH_COLOR
    return np.vstack([pts, ground]), np.vstack([cols, gcols])


def _write_ply(path, pts, cols=None):
    fields = [("x", "<f4"), ("y", "<f4"), ("z", "<f4")]
    header = ["ply", "format binary_little_endian 1.0", f"element vertex {len(pts)}",
              "property float x", "property float y", "property float z"]
    if cols is not None:
        fields += [("red", "u1"), ("green", "u1"), ("blue", "u1")]
        header += ["property uchar red", "property uchar green", "property uchar blue"]
    data = np.empty(len(pts), dtype=fields)
    data["x"], data["y"], data["z"] = pts[:, 0], pts[:, 1], pts[:, 2]
    if cols is not None:
        data["red"], data["green"], data["blue"] = cols[:, 0], cols[:, 1], cols[:, 2]
    path.write_bytes(("\n".join(header + ["end_header"]) + "\n").encode() + data.tobytes())


def _quaternion(m):
    """(x, y, z, w) of a rotation matrix."""
    t = np.trace(m)
    if t > 0:
        s = 2 * math.sqrt(t + 1)
        return ((m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4)
    i = int(np.argmax(np.diag(m)))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = 2 * math.sqrt(1 + m[i, i] - m[j, j] - m[k, k])
    q = [0.0, 0.0, 0.0, (m[k, j] - m[j, k]) / s]
    q[i], q[j], q[k] = s / 4, (m[j, i] + m[i, j]) / s, (m[k, i] + m[i, k]) / s
    return tuple(q)


def tag_poses():
    """id -> (position, quaternion), in the tag frame RTAB-Map and OpenCV use: x right and y
    up as seen from in front, z out of the face."""
    out = {}
    for tid, (centre, facing) in sorted(world.TAGS.items()):
        f = math.radians(facing)
        m = np.array([[-math.sin(f), 0.0, math.cos(f)],
                      [math.cos(f), 0.0, math.sin(f)],
                      [0.0, 1.0, 0.0]])
        out[tid] = (centre, _quaternion(m))
    return out


def export(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    pts, cols = obstacles()
    _write_ply(folder / "map_obstacles.ply", pts)
    _write_ply(folder / "map_cloud.ply", pts, cols)
    lines = ["# Tag pose in map: position (m), orientation quaternion (x, y, z, w); the tag's z",
             "# axis points out of its face. From the sim garden (sim.export_map).", "tags:"]
    for tid, (p, q) in tag_poses().items():
        lines += [f"  {tid}:", f"    position: [{p[0]:.4f}, {p[1]:.4f}, {p[2]:.4f}]",
                  f"    orientation: [{q[0]:.5f}, {q[1]:.5f}, {q[2]:.5f}, {q[3]:.5f}]"]
    (folder / "tag_poses.yaml").write_text("\n".join(lines) + "\n")
    waypoints = folder / "waypoints.yaml"
    if not waypoints.exists():
        home = "".join(f"\n    {k}: {v}" for k, v in HOME.items())
        waypoints.write_text(f"waypoints:\n  home:{home}\nroute: []\n")
    return len(pts)


if __name__ == "__main__":
    print(f"{export(sys.argv[1])} points written to {sys.argv[1]}")
