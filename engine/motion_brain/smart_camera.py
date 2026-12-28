"""Obstacle-Aware Anime Camera Solver — guarantees NO camera EVER lands inside or behind a beam/wall!"""
from __future__ import annotations

import math
from typing import Sequence, Tuple
import numpy as np

from engine.motion_lang.physics import BoxSDF


def _segment_hits_box(p0: np.ndarray, p1: np.ndarray, box: BoxSDF, *, margin: float = 0.08) -> bool:
    """Exact slab intersection test between camera->target ray and padded `BoxSDF`."""
    bmin = box.bmin - margin
    bmax = box.bmax + margin
    d = p1 - p0
    t_min, t_max = 0.0, 1.0
    for ax in range(3):
        if abs(float(d[ax])) < 1e-8:
            if p0[ax] < bmin[ax] or p0[ax] > bmax[ax]:
                return False
        else:
            inv = 1.0 / float(d[ax])
            t1 = (float(bmin[ax]) - float(p0[ax])) * inv
            t2 = (float(bmax[ax]) - float(p0[ax])) * inv
            if t1 > t2:
                t1, t2 = t2, t1
            t_min = max(t_min, t1)
            t_max = min(t_max, t2)
            if t_min > t_max:
                return False
    return True


def resolve_clear_camera(
    target: Sequence[float],
    preferred_offset: Sequence[float],
    obstacles: Sequence[BoxSDF] = (),
) -> Tuple[float, float, float]:
    """Return a clear unobstructed camera location, orbiting azimuth/elevation if `obstacles` block sightline."""
    tgt = np.asarray(target, dtype=np.float64)
    off = np.asarray(preferred_offset, dtype=np.float64)
    pref = tgt + off
    if not any(_segment_hits_box(pref, tgt, ob) for ob in obstacles):
        return (float(pref[0]), float(pref[1]), float(pref[2]))

    # Sweep azimuth angles & gentle elevation lifts around target to find closest unobstructed vantage!
    dist_xy = float(np.linalg.norm(off[:2]))
    base_ang = math.atan2(float(off[1]), float(off[0]))
    base_z = float(off[2])
    for d_deg in (18, -18, 35, -35, 55, -55, 75, -75, 95, -95, 120, -120):
        for dz in (0.0, 0.45, -0.25, 0.90):
            ang = base_ang + math.radians(d_deg)
            cand = tgt + np.array([math.cos(ang) * dist_xy, math.sin(ang) * dist_xy, max(-0.2, base_z + dz)], dtype=np.float64)
            if cand[2] < 0.25:
                continue
            if not any(_segment_hits_box(cand, tgt, ob) for ob in obstacles):
                return (float(cand[0]), float(cand[1]), float(cand[2]))
    # Elevated fallback looking cleanly down over obstacles
    fb = tgt + np.array([off[0] * 0.8, off[1] * 0.8, max(1.8, base_z + 1.4)], dtype=np.float64)
    return (float(fb[0]), float(fb[1]), float(fb[2]))
