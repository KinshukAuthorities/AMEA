"""AMEA Motion Language (AML) — Physics Laws: ZMP Lean, Ballistic Arcs, Pendulum Arms & Obstacle SDFs."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Tuple
import numpy as np

GRAVITY = 9.81


@dataclass
class BoxSDF:
    """Axis-aligned 3D obstacle box (`center`, `half_extents`) for exact collision-free clearance."""
    name: str
    center: Tuple[float, float, float]
    size: Tuple[float, float, float]  # full width (X, Y, Z)
    kind: str = "solid"               # "overhead_beam" | "vault_box" | "wall" | "solid"

    @property
    def bmin(self) -> np.ndarray:
        c = np.asarray(self.center, dtype=np.float64)
        return c - 0.5 * np.asarray(self.size, dtype=np.float64)

    @property
    def bmax(self) -> np.ndarray:
        c = np.asarray(self.center, dtype=np.float64)
        return c + 0.5 * np.asarray(self.size, dtype=np.float64)

    def signed_distance(self, pt: np.ndarray) -> float:
        c = np.asarray(self.center, dtype=np.float64)
        h = 0.5 * np.asarray(self.size, dtype=np.float64)
        q = np.abs(pt - c) - h
        outside = float(np.linalg.norm(np.maximum(q, 0.0)))
        inside = min(float(np.max(q)), 0.0)
        return outside + inside

    def push_out(self, pt: np.ndarray, radius: float) -> Tuple[np.ndarray, bool]:
        """Push point outside box by `radius` along minimum penetration normal."""
        sd = self.signed_distance(pt)
        if sd >= radius:
            return pt, False
        c = np.asarray(self.center, dtype=np.float64)
        h = 0.5 * np.asarray(self.size, dtype=np.float64)
        d = pt - c
        q = np.abs(d) - h
        if float(np.max(q)) < 0.0:
            # Inside box: exit along closest face axis
            ax = int(np.argmax(q))
            sgn = 1.0 if d[ax] >= 0.0 else -1.0
            out = pt.copy()
            out[ax] = c[ax] + sgn * (h[ax] + radius)
            return out, True
        closest = np.clip(pt, c - h, c + h)
        diff = pt - closest
        n = float(np.linalg.norm(diff))
        if n < 1e-8:
            out = pt.copy()
            out[2] = c[2] + h[2] + radius
            return out, True
        return closest + (diff / n) * radius, True


def zmp_lean_pitch(a_fwd: float, *, max_fwd_deg: float = 38.0, max_back_deg: float = 52.0) -> float:
    """Real physics Zero-Moment-Point pitch angle: lean forward when accelerating, back when braking/sliding!"""
    ang = math.degrees(math.atan2(a_fwd, GRAVITY))
    return max(-max_back_deg, min(max_fwd_deg, ang))


def ballistic_height(t_norm: float, z0: float, z1: float, apex_height: float) -> float:
    """Exact parabolic gravity flight arc matching `z(0)=z0`, `z(1)=z1`, and peak `apex_height`."""
    t = max(0.0, min(1.0, t_norm))
    base = (1.0 - t) * z0 + t * z1
    peak_extra = max(0.0, apex_height - 0.5 * (z0 + z1))
    return base + 4.0 * peak_extra * t * (1.0 - t)


def smooth_curve_1d(arr: np.ndarray, sigma: float = 1.2) -> np.ndarray:
    """Pure-NumPy Gaussian temporal smoothing preserving endpoints cleanly (zero scipy dependency)."""
    if sigma <= 1e-4 or arr.shape[0] < 5:
        return arr
    rad = max(1, int(math.ceil(3.0 * sigma)))
    xs = np.arange(-rad, rad + 1, dtype=np.float64)
    k = np.exp(-0.5 * (xs / sigma) ** 2)
    k /= np.sum(k)
    pad = np.pad(arr, [(rad, rad)] + [(0, 0)] * (arr.ndim - 1), mode="edge")
    out = np.zeros_like(arr, dtype=np.float64)
    for i in range(k.size):
        out += k[i] * pad[i:i + arr.shape[0]]
    return out


def pendulum_arm_target(
    shoulder: np.ndarray,
    dims_upper: float,
    dims_fore: float,
    phase_rad: float,
    side_sign: float,
    *,
    swing_amp_rad: float = 0.56,
    elbow_flex_rad: float = 1.56,
    lat_out_m: float = 0.068,
    torso_pitch_rad: float = 0.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """True curved pendulum sprinter/runner arm arc (hip-pocket <-> cheek, ZERO air-punching!).

    At `phase_rad = 0`: shoulder swings FORWARD, elbow stays BELOW shoulder, hand curls up near cheek/chest.
    At `phase_rad = pi`: shoulder swings BACK past hip, hand sweeps cleanly beside the hip pocket!
    """
    sh_swing = swing_amp_rad * math.cos(phase_rad) - 0.02 + torso_pitch_rad * 0.18
    flex = max(1.18, min(1.96, elbow_flex_rad + 0.18 * math.cos(phase_rad)))

    el = shoulder + np.array([
        dims_upper * math.sin(sh_swing),
        side_sign * lat_out_m,
        -dims_upper * math.cos(sh_swing),
    ], dtype=np.float64)

    fa_ang = sh_swing + flex
    inward = -side_sign * 0.055 * max(0.0, math.cos(phase_rad))
    hand = el + np.array([
        dims_fore * math.sin(fa_ang),
        inward,
        -dims_fore * math.cos(fa_ang),
    ], dtype=np.float64)
    return el, hand
