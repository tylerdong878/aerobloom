"""3D path planning on a voxel distance field. No ROS here, so it can be tested offline.

Map: occupied voxel centres -> occupancy grid -> ESDF (distance to the nearest obstacle).
Search: A* over 26-connected voxels, only where clearance >= safety radius, with extra
cost near obstacles so paths keep to the middle of free space.
Smoothing: greedy line-of-sight shortcutting against the ESDF, then resampling.

Space that is not occupied counts as free (RTAB-Map's OctoMap has no free-space
layer here), so planning is confined to the mapped bounding box plus a margin.
"""
import heapq
import math

import numpy as np
from scipy.ndimage import distance_transform_edt

NEIGHBOURS = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
              if (dx, dy, dz) != (0, 0, 0)]


class DistanceMap:
    def __init__(self, obstacles, extra_points, resolution, margin, z_min, z_max):
        """obstacles: (N, 3) occupied voxel centres. extra_points: positions that must be
        inside the grid (start, goal, current path). Planning is limited to z_min..z_max."""
        self.res = resolution
        self.z_min, self.z_max = z_min, z_max
        pts = np.vstack([obstacles, extra_points]) if len(obstacles) else np.asarray(extra_points)
        lo = pts.min(axis=0) - margin
        hi = pts.max(axis=0) + margin
        lo[2], hi[2] = min(lo[2], z_min - margin), max(hi[2], z_max + margin)
        self.origin = lo
        self.shape = tuple(np.ceil((hi - lo) / resolution).astype(int) + 1)

        occupied = np.zeros(self.shape, bool)
        if len(obstacles):
            idx = np.floor((obstacles - lo) / resolution + 0.5).astype(int)
            inside = np.all((idx >= 0) & (idx < self.shape), axis=1)
            occupied[tuple(idx[inside].T)] = True
        self.dist = (distance_transform_edt(~occupied) * resolution if occupied.any()
                     else np.full(self.shape, np.inf))

        z = self.origin[2] + np.arange(self.shape[2]) * resolution
        self.z_ok = (z >= z_min) & (z <= z_max)

    def index(self, p):
        return tuple(np.floor((np.asarray(p) - self.origin) / self.res + 0.5).astype(int))

    def point(self, i):
        return self.origin + np.asarray(i) * self.res

    def inside(self, i):
        return all(0 <= i[k] < self.shape[k] for k in range(3))

    def clearance(self, p):
        i = self.index(p)
        return float(self.dist[i]) if self.inside(i) else 0.0

    def free(self, p, safety):
        i = self.index(p)
        return self.inside(i) and self.z_ok[i[2]] and self.dist[i] >= safety

    def segment_free(self, a, b, safety):
        n = max(2, int(math.ceil(np.linalg.norm(b - a) / (self.res * 0.5))) + 1)
        return all(self.free(a + (b - a) * t, safety) for t in np.linspace(0.0, 1.0, n))

    def nearest_free(self, p, safety, radius):
        """Closest traversable voxel to p within radius, or None. The drone often starts
        somewhere the map calls blocked (on the floor, next to the takeoff pad)."""
        if self.free(p, safety):
            return self.index(p)
        c = np.array(self.index(p))
        r = int(math.ceil(radius / self.res))
        lo, hi = np.maximum(c - r, 0), np.minimum(c + r + 1, self.shape)
        if np.any(lo >= hi):
            return None
        window = self.dist[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]] >= safety
        window &= self.z_ok[lo[2]:hi[2]][None, None, :]
        cand = np.argwhere(window)
        if not len(cand):
            return None
        cand += lo
        d = np.linalg.norm(cand - c, axis=1)
        best = np.argmin(d)
        return tuple(cand[best]) if d[best] <= r else None


def astar(dmap, start, goal, safety, comfort, max_expansions=400000):
    """Voxel path from start to goal (index tuples), or None."""
    traversable = (dmap.dist >= safety) & dmap.z_ok[None, None, :]
    # Penalty grows as clearance drops from comfort to safety
    penalty = np.clip((comfort - dmap.dist) / max(comfort - safety, 1e-6), 0.0, 1.0) * 2.0

    goal_p = np.asarray(goal, float)
    g = {start: 0.0}
    parent = {start: None}
    heap = [(0.0, start)]
    closed = set()
    steps = [(n, math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)) for n in NEIGHBOURS]

    while heap and len(closed) < max_expansions:
        _, cur = heapq.heappop(heap)
        if cur == goal:
            path = []
            while cur is not None:
                path.append(cur)
                cur = parent[cur]
            return path[::-1]
        if cur in closed:
            continue
        closed.add(cur)
        gc = g[cur]
        for (dx, dy, dz), length in steps:
            nxt = (cur[0] + dx, cur[1] + dy, cur[2] + dz)
            if not (0 <= nxt[0] < dmap.shape[0] and 0 <= nxt[1] < dmap.shape[1]
                    and 0 <= nxt[2] < dmap.shape[2]):
                continue
            if nxt in closed or not traversable[nxt]:
                continue
            cost = gc + length * (1.0 + penalty[nxt])
            if cost < g.get(nxt, math.inf):
                g[nxt] = cost
                parent[nxt] = cur
                h = math.dist(nxt, goal_p)
                heapq.heappush(heap, (cost + h, nxt))
    return None


def shortcut(dmap, points, safety):
    """Greedy line-of-sight smoothing: from each kept point, jump to the farthest visible one."""
    out = [points[0]]
    i = 0
    while i < len(points) - 1:
        j = len(points) - 1
        while j > i + 1 and not dmap.segment_free(points[i], points[j], safety):
            j -= 1
        out.append(points[j])
        i = j
    return out


def resample(points, spacing):
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / spacing)))
        out.extend(a + (b - a) * (k / n) for k in range(1, n + 1))
    return np.array(out)


def plan(obstacles, start, goal, resolution=0.1, safety=0.4, comfort=0.8, margin=1.0,
         z_min=0.4, z_max=2.5, snap_radius=0.6, spacing=0.1):
    """Smoothed path (M, 3) from start to goal in map coordinates, or (None, reason)."""
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    dmap = DistanceMap(obstacles, np.array([start, goal]), resolution, margin, z_min, z_max)
    s = dmap.nearest_free(start, safety, snap_radius)
    if s is None:
        return None, "start is too close to obstacles or outside the altitude band"
    gi = dmap.nearest_free(goal, safety, snap_radius)
    if gi is None:
        return None, "goal is too close to obstacles or outside the altitude band"
    voxels = astar(dmap, s, gi, safety, comfort)
    if voxels is None:
        return None, "no collision-free path"
    pts = [dmap.point(v) for v in voxels]
    pts[0] = start if dmap.free(start, safety) else pts[0]
    smooth = shortcut(dmap, pts, safety)
    if not dmap.free(start, safety):
        smooth.insert(0, start)  # climb or back out of the blocked start first
    return resample(smooth, spacing), dmap


def path_clear(obstacles, path, resolution, safety, z_min, z_max):
    """Whether a planned path still keeps its clearance against an updated map."""
    dmap = DistanceMap(obstacles, path, resolution, 0.5, z_min, z_max)
    return all(dmap.clearance(p) >= safety * 0.8 for p in path[1:])
