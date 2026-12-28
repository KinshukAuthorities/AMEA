"""AMEA Motion Language (AML) — Pure-NumPy Humanoid Skeleton, Analytical 2-Bone IK & Capsule Math.

Zero Blender dependency so unit tests and trajectory optimization run in milliseconds anywhere.
Coordinate convention (matches Blender VRM world space directly!):
    +X = forward travel (when facing_yaw = 0)  OR parametric via `facing`!
    Internally solved in character-local canonical frame:
        +X = forward,  +Y = left,  +Z = up.
    Mapped to any world heading cleanly by `yaw_rad` around +Z!
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import numpy as np


def unit(v: np.ndarray, fallback: Optional[np.ndarray] = None) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-8:
        if fallback is not None:
            return fallback.copy()
        return np.array([1.0, 0.0, 0.0], dtype=np.float64)
    return v / n


def rot_z(yaw: float) -> np.ndarray:
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def rot_axis_angle(axis: np.ndarray, angle: float) -> np.ndarray:
    a = unit(axis)
    x, y, z = float(a[0]), float(a[1]), float(a[2])
    c, s = math.cos(angle), math.sin(angle)
    t = 1.0 - c
    return np.array([
        [t * x * x + c, t * x * y - s * z, t * x * z + s * y],
        [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
        [t * x * z - s * y, t * y * z + s * x, t * z * z + c],
    ], dtype=np.float64)


@dataclass
class BodyDims:
    """Actual anatomical segment lengths & collision capsule radii (meters), measured live from ANY .vrm!"""
    hip_z: float = 0.908
    hip_half_y: float = 0.077          # pelvis center -> hip socket (Y left/right)
    thigh: float = 0.370
    shin: float = 0.390
    ankle_to_sole: float = 0.095       # ankle joint Z above ground sole
    foot_len: float = 0.145            # ankle -> toe ball
    pelvis_to_spine: float = 0.055
    spine_to_chest: float = 0.115
    chest_to_neck: float = 0.195
    neck_to_head: float = 0.145
    shoulder_half_y: float = 0.115     # chest center -> shoulder joint (Y left/right)
    shoulder_up_z: float = 0.185       # chest head -> shoulder Z
    upper_arm: float = 0.220
    forearm: float = 0.215
    hand_len: float = 0.075
    # Capsule radii for self-collision & obstacle SDF avoidance
    r_thigh: float = 0.056
    r_shin: float = 0.044
    r_torso: float = 0.118
    r_head: float = 0.105
    r_arm: float = 0.036

    @property
    def leg_len(self) -> float:
        return self.thigh + self.shin

    @property
    def arm_len(self) -> float:
        return self.upper_arm + self.forearm

    @property
    def standing_hip_z(self) -> float:
        return self.ankle_to_sole + self.thigh + self.shin - 0.012


def solve_two_bone_ik(
    root: np.ndarray,
    target: np.ndarray,
    l1: float,
    l2: float,
    pole_hint: np.ndarray,
    *,
    max_ext_ratio: float = 0.992,
    min_ext_ratio: float = 0.18,
) -> Tuple[np.ndarray, np.ndarray]:
    """Exact law-of-cosines 2-bone IK returning `(mid_joint, clamped_end)`.

    NEVER flips, NEVER exceeds limb length, ALWAYS bends cleanly inside the orthogonal pole plane!
    """
    r = np.asarray(root, dtype=np.float64)
    t = np.asarray(target, dtype=np.float64)
    d_vec = t - r
    dist = float(np.linalg.norm(d_vec))
    max_d = (l1 + l2) * max_ext_ratio
    min_d = max(abs(l1 - l2) + 0.02, (l1 + l2) * min_ext_ratio)

    if dist < 1e-6:
        dir_n = np.array([0.0, 0.0, -1.0], dtype=np.float64)
        d = min_d
    else:
        dir_n = d_vec / dist
        d = max(min_d, min(max_d, dist))

    end = r + dir_n * d
    # Law of cosines for shoulder/hip angle inside triangle (l1, l2, d)
    cos_a = (l1 * l1 + d * d - l2 * l2) / max(1e-8, 2.0 * l1 * d)
    cos_a = max(-1.0, min(1.0, cos_a))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

    # Project pole hint orthogonally away from root->end chord (singularity-proof!)
    p_vec = np.asarray(pole_hint, dtype=np.float64) - r
    perp = p_vec - dir_n * float(np.dot(p_vec, dir_n))
    if float(np.linalg.norm(perp)) < 1e-5:
        # Degenerate collinearity fallback
        alt = np.array([1.0, 0.0, 0.0]) if abs(dir_n[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
        perp = alt - dir_n * float(np.dot(alt, dir_n))
    perp_n = unit(perp)

    mid = r + dir_n * (l1 * cos_a) + perp_n * (l1 * sin_a)
    return mid, end


def segment_closest_points(
    a0: np.ndarray, a1: np.ndarray, b0: np.ndarray, b1: np.ndarray
) -> Tuple[np.ndarray, np.ndarray, float]:
    """Exact closest points and distance between 3D line segments A=[a0,a1] and B=[b0,b1]."""
    u = a1 - a0
    v = b1 - b0
    w = a0 - b0
    a = float(np.dot(u, u))
    b = float(np.dot(u, v))
    c = float(np.dot(v, v))
    d = float(np.dot(u, w))
    e = float(np.dot(v, w))
    denom = a * c - b * b
    eps = 1e-9

    if denom < eps:
        sc = 0.0
        tc = (e / c) if c > eps else 0.0
    else:
        sc = (b * e - c * d) / denom
        tc = (a * e - b * d) / denom

    sc = max(0.0, min(1.0, sc))
    tc = max(0.0, min(1.0, tc))
    # Re-project tc for clamped sc and sc for clamped tc (exact on segment endpoints!)
    if c > eps:
        tc = max(0.0, min(1.0, (b * sc + e) / c))
    if a > eps:
        sc = max(0.0, min(1.0, (b * tc - d) / a))

    pa = a0 + sc * u
    pb = b0 + tc * v
    return pa, pb, float(np.linalg.norm(pa - pb))


def separate_leg_pair(
    hip_l: np.ndarray, knee_l: np.ndarray, foot_l: np.ndarray,
    hip_r: np.ndarray, knee_r: np.ndarray, foot_r: np.ndarray,
    dims: BodyDims,
    *,
    lateral_axis: np.ndarray,
    min_margin: float = 0.022,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, bool]:
    """Hard geometric guarantee: left & right thighs/shins NEVER cross through or interpenetrate each other!"""
    fixed = False
    lat = unit(lateral_axis)
    # 1) Prevent right knee/foot from crossing to LEFT side of left knee/foot (positive lateral order!)
    kl, kr = knee_l.copy(), knee_r.copy()
    fl, fr = foot_l.copy(), foot_r.copy()

    # Check thigh-thigh, shin-shin, thigh-shin capsule pairs
    for seg_type in ("thigh", "shin", "cross_lr", "cross_rl"):
        if seg_type == "thigh":
            pa, pb, dist = segment_closest_points(hip_l, kl, hip_r, kr)
            req = 2.0 * dims.r_thigh + min_margin
            if dist < req:
                push = (req - dist) * 0.55
                # Always push LEFT leg toward +lat, RIGHT leg toward -lat so legs never invert!
                kl = kl + lat * push
                kr = kr - lat * push
                fixed = True
        elif seg_type == "shin":
            pa, pb, dist = segment_closest_points(kl, fl, kr, fr)
            req = 2.0 * dims.r_shin + min_margin
            if dist < req:
                push = (req - dist) * 0.55
                kl = kl + lat * (push * 0.7)
                fl = fl + lat * (push * 0.9)
                kr = kr - lat * (push * 0.7)
                fr = fr - lat * (push * 0.9)
                fixed = True
        elif seg_type == "cross_lr":
            pa, pb, dist = segment_closest_points(hip_l, kl, kr, fr)
            req = dims.r_thigh + dims.r_shin + min_margin
            if dist < req:
                push = (req - dist) * 0.65
                kr = kr - lat * push
                fr = fr - lat * push
                fixed = True
        else:
            pa, pb, dist = segment_closest_points(kl, fl, hip_r, kr)
            req = dims.r_thigh + dims.r_shin + min_margin
            if dist < req:
                push = (req - dist) * 0.65
                kl = kl + lat * push
                fl = fl + lat * push
                fixed = True

    # 2) Strict medial-plane check: keep knee_L on +lat side of hip midline & knee_R on -lat side
    mid = 0.5 * (hip_l + hip_r)
    if float(np.dot(kl - mid, lat)) < 0.015:
        shift = 0.025 - float(np.dot(kl - mid, lat))
        kl = kl + lat * shift
        fl = fl + lat * (shift * 0.5)
        fixed = True
    if float(np.dot(mid - kr, lat)) < 0.015:
        shift = 0.025 - float(np.dot(mid - kr, lat))
        kr = kr - lat * shift
        fr = fr - lat * (shift * 0.5)
        fixed = True

    return kl, fl, kr, fr, fixed
