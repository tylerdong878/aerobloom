"""3D path planning on a voxel distance field. No ROS here, so it can be tested offline.

Map: occupied voxel centres -> occupancy grid -> ESDF (distance to the nearest obstacle),
plus the free voxels RTAB-Map ray traced, so seen-free space can be told apart from space
the camera never saw.
Search: A* over 26-connected voxels, only where clearance >= safety radius, with extra
cost near obstacles (keeps to the middle of free space) and in unseen space.
Smoothing: greedy line-of-sight shortcutting against the ESDF, then resampling.
"""
import heapq
import math

import numpy as np
from scipy.ndimage import distance_transform_edt

NEIGHBOURS = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
              if (dx, dy, dz) != (0, 0, 0)]


class DistanceMap:
    def __init__(self, obstacles, extra_points, resolution, margin, z_min, z_max, free=None):
        """obstacles, free: (N, 3) occupied / ray-traced free voxel centres. extra_points:
        positions that must be inside the grid (start, goal, path). Planning is limited to
        z_min..z_max. Without free voxels, everything not occupied counts as seen."""
        self.res = resolution
        self.z_min, self.z_max = z_min, z_max
        pts = np.vstack([obstacles, extra_points]) if len(obstacles) else np.asarray(extra_points)
        lo = pts.min(axis=0) - margin
        hi = pts.max(axis=0) + margin
        lo[2], hi[2] = min(lo[2], z_min - margin), max(hi[2], z_max + margin)
        self.origin = lo
        self.shape = tuple(np.ceil((hi - lo) / resolution).astype(int) + 1)

        occupied = self.voxelize(obstacles)
        self.dist = (distance_transform_edt(~occupied) * resolution if occupied.any()
                     else np.full(self.shape, np.inf))
        self.seen = (self.voxelize(free) | occupied) if free is not None and len(free) \
            else np.ones(self.shape, bool)

        z = self.origin[2] + np.arange(self.shape[2]) * resolution
        self.z_ok = (z >= z_min) & (z <= z_max)

    def voxelize(self, points):
        grid = np.zeros(self.shape, bool)
        if points is not None and len(points):
            idx = np.floor((points - self.origin) / self.res + 0.5).astype(int)
            inside = np.all((idx >= 0) & (idx < self.shape), axis=1)
            grid[tuple(idx[inside].T)] = True
        return grid

    def index(self, p):
        return tuple(np.floor((np.asarray(p) - self.origin) / self.res + 0.5).astype(int))

    def point(self, i):
        return self.origin + np.asarray(i) * self.res

    def inside(self, i):
        return all(0 <= i[k] < self.shape[k] for k in range(3))

    def clearance(self, p):
        i = self.index(p)
        return float(self.dist[i]) if self.inside(i) else 0.0

    def is_seen(self, p):
        i = self.index(p)
        return self.inside(i) and bool(self.seen[i])

    def free(self, p, safety):
        i = self.index(p)
        return self.inside(i) and self.z_ok[i[2]] and self.dist[i] >= safety

    def samples(self, a, b):
        n = max(2, int(math.ceil(np.linalg.norm(b - a) / (self.res * 0.5))) + 1)
        return [a + (b - a) * t for t in np.linspace(0.0, 1.0, n)]

    def segment_free(self, a, b, safety, seen_only=False):
        return all(self.free(p, safety) and (not seen_only or self.is_seen(p))
                   for p in self.samples(a, b))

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


def astar(dmap, start, goal, safety, comfort, unseen_cost, z_cruise=None, alt_weight=0.0,
          h_weight=1.0, region=None, max_expansions=400000):
    """Voxel path from start to goal (index tuples), or None. unseen_cost multiplies the
    cost of space the camera never saw; None blocks it outright. alt_weight adds cost per
    metre away from z_cruise, so it keeps to the aisles instead of going over things unless
    that is clearly shorter. h_weight > 1 is weighted A*: much faster, slightly longer paths."""
    traversable = (dmap.dist >= safety) & dmap.z_ok[None, None, :]
    if region is not None:
        traversable &= region
    if unseen_cost is None:
        traversable &= dmap.seen
        traversable[start] = traversable[goal] = True
    # Penalty grows as clearance drops from comfort to safety
    factor = 1.0 + np.clip((comfort - dmap.dist) / max(comfort - safety, 1e-6), 0.0, 1.0) * 2.0
    if unseen_cost is not None:
        factor = np.where(dmap.seen, factor, factor * unseen_cost)
    if z_cruise is not None and alt_weight > 0:
        z = dmap.origin[2] + np.arange(dmap.shape[2]) * dmap.res
        factor = factor * (1.0 + alt_weight * np.abs(z - z_cruise))[None, None, :]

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
            cost = gc + length * factor[nxt]
            if cost < g.get(nxt, math.inf):
                g[nxt] = cost
                parent[nxt] = cur
                heapq.heappush(heap, (cost + h_weight * math.dist(nxt, goal_p), nxt))
    return None


def shortcut(dmap, points, safety):
    """Greedy line-of-sight smoothing: from each kept point, jump to the farthest visible one.
    A shortcut may not cut through unseen space the original route kept out of."""
    seen = [dmap.is_seen(p) for p in points]
    out = [points[0]]
    i = 0
    while i < len(points) - 1:
        j = len(points) - 1
        while j > i + 1 and not dmap.segment_free(points[i], points[j], safety,
                                                  seen_only=all(seen[i:j + 1])):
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


def plan(obstacles, start, goal, free=None, resolution=0.1, safety=0.4, comfort=0.8,
         unseen_cost=4.0, margin=1.0, z_min=0.4, z_max=2.5, snap_radius=0.6, spacing=0.1,
         z_cruise=None, alt_weight=1.5, h_weight=2.5, crop=(2.5, 5.0)):
    """(path (M, 3), DistanceMap) from start to goal in map coordinates, or (None, reason).
    Searches within each `crop` margin (m) of the start-goal box in turn (fast on big maps),
    then the whole map if none finds a path."""
    start, goal = np.asarray(start, float), np.asarray(goal, float)
    kw = dict(free=free, resolution=resolution, safety=safety, comfort=comfort,
              unseen_cost=unseen_cost, margin=margin, z_min=z_min, z_max=z_max,
              snap_radius=snap_radius, spacing=spacing, z_cruise=z_cruise,
              alt_weight=alt_weight, h_weight=h_weight)
    for margin_ in crop or ():
        result = _plan(obstacles, start, goal, region_margin=margin_, **kw)
        if result[0] is not None:
            return result
    return _plan(obstacles, start, goal, region_margin=None, **kw)


def _plan(obstacles, start, goal, free, resolution, safety, comfort, unseen_cost, margin,
          z_min, z_max, snap_radius, spacing, z_cruise, alt_weight, h_weight, region_margin):
    region = None
    if region_margin:
        lo = np.minimum(start, goal) - region_margin
        hi = np.maximum(start, goal) + region_margin
        lo[2], hi[2] = z_min, z_max
        # Keep obstacles a band beyond the search region so clearance near its edge is exact
        band = comfort + 2 * resolution
        keep = lambda pts: pts[np.all((pts >= lo - band) & (pts <= hi + band), axis=1)]
        obstacles = keep(obstacles)
        free = keep(free) if free is not None and len(free) else free
    dmap = DistanceMap(obstacles, np.array([start, goal]), resolution, margin, z_min, z_max, free)
    if region_margin:
        idx = np.indices(dmap.shape).reshape(3, -1).T
        pts = dmap.origin + idx * resolution
        region = np.all((pts >= lo) & (pts <= hi), axis=1).reshape(dmap.shape)
    s = dmap.nearest_free(start, safety, snap_radius)
    if s is None:
        return None, "start is too close to obstacles or outside the altitude band"
    gi = dmap.nearest_free(goal, safety, snap_radius)
    if gi is None:
        return None, "goal is too close to obstacles or outside the altitude band"
    voxels = astar(dmap, s, gi, safety, comfort, unseen_cost, z_cruise, alt_weight, h_weight,
                   region)
    if voxels is None:
        where = " through seen space" if unseen_cost is None else ""
        return None, f"no collision-free path{where}"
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


def standoff(obstacles, target, approach_from, distance, height, safety, z_min, z_max,
             resolution=0.1, spread=180):
    """Where to hover to look at target: `distance` back from it horizontally, `height`
    above it, facing it, with a clear line of sight. Tries the side the drone approaches
    from first, then works around the target, then backs off and climbs if the area is
    too cluttered, never more than `spread` degrees off the approach side. Returns
    (position, yaw) or None."""
    target = np.asarray(target, float)
    away = np.asarray(approach_from, float)[:2] - target[:2]
    base = math.atan2(away[1], away[0]) if np.linalg.norm(away) > 1e-3 else 0.0
    candidates = []
    for scale, extra in ((1.0, 0.0), (1.3, 0.0), (1.0, 0.3), (1.6, 0.3), (2.0, 0.3), (2.0, 0.6)):
        d, z = distance * scale, min(max(target[2] + height + extra, z_min), z_max)
        for k in range(12):
            if 30 * ((k + 1) // 2) > spread:
                continue
            a = base + math.radians(30 * ((k + 1) // 2) * (1 if k % 2 else -1))
            candidates.append(
                np.array([target[0] + d * math.cos(a), target[1] + d * math.sin(a), z]))
    dmap = DistanceMap(obstacles, np.vstack([candidates, target]), resolution, 1.0, z_min, z_max)
    for p in candidates:
        if not dmap.free(p, safety):
            continue
        # Line of sight: nothing solid between camera and target, short of the target itself.
        # The target sits on a surface, so stop a voxel further short: on the grid, a point
        # 0.3 m off a surface may measure only one voxel of clearance, and fail or pass
        # depending on how the surface lines up with the voxels
        short = min(0.3, distance * 0.5) + resolution
        reach = 1.0 - short / max(np.linalg.norm(target - p), 1e-6)
        if all(dmap.clearance(q) > resolution for q in dmap.samples(p, p + (target - p) * reach)):
            return p, math.atan2(target[1] - p[1], target[0] - p[0])
    return None
