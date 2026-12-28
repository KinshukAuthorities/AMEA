"""Exact analytical 2-bone IK solver & quaternion joint-aim helpers (pure NumPy / math, zero drift).

Guarantees strictly constant limb segment lengths (L1, L2) for grounded foot-planting,
exact fist-to-target impacts, high guards, kicks, and blade-to-blade clashes!
"""
from __future__ import annotations

import math
from typing import Tuple
import numpy as np


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-8 else np.array([0.0, 0.0, 1.0], dtype=np.float64)


def solve_two_bone_ik(
    root_pos: np.ndarray,
    target_pos: np.ndarray,
    L1: float,
    L2: float,
    pole_dir: np.ndarray,
    *,
    max_reach_frac: float = 0.994,
) -> Tuple[np.ndarray, np.ndarray]:
    """Compute exact mid-joint (knee/elbow) and clamped end-joint (ankle/wrist) in world space.

    Preserves ||mid - root|| == L1 and ||end - mid|| == L2 strictly without limb stretching!
    """
    r = np.asarray(root_pos, dtype=np.float64)
    t = np.asarray(target_pos, dtype=np.float64)
    pole = np.asarray(pole_dir, dtype=np.float64)

    delta = t - r
    dist = float(np.linalg.norm(delta))
    min_d = abs(L1 - L2) + 1e-4
    max_d = (L1 + L2) * max_reach_frac
    d = max(min_d, min(max_d, dist))
    dir_u = _norm(delta) if dist > 1e-6 else np.array([0.0, 0.0, -1.0], dtype=np.float64)

    # Project pole vector perpendicular to root->target axis (deterministic bend plane!)
    bend = pole - float(np.dot(pole, dir_u)) * dir_u
    if float(np.linalg.norm(bend)) < 1e-6:
        fallback = np.array([0.0, -1.0, 0.0]) if abs(dir_u[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
        bend = fallback - float(np.dot(fallback, dir_u)) * dir_u
    bend_u = _norm(bend)

    # Law of cosines along root->target axis
    cos_a = (L1 * L1 + d * d - L2 * L2) / max(2.0 * L1 * d, 1e-8)
    cos_a = max(-1.0, min(1.0, cos_a))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

    mid = r + dir_u * (L1 * cos_a) + bend_u * (L1 * sin_a)
    end = r + dir_u * d
    return mid, end


def basis_from_aim(down_dir: np.ndarray, hint_fwd: np.ndarray) -> np.ndarray:
    """Build right-handed 3x3 rotation matrix whose local -Z aligns with `down_dir` and local -Y leans toward `hint_fwd`."""
    z_ax = -_norm(np.asarray(down_dir, dtype=np.float64))  # bone points along -Z
    y_neg = np.asarray(hint_fwd, dtype=np.float64)
    y_neg = y_neg - float(np.dot(y_neg, z_ax)) * z_ax
    if float(np.linalg.norm(y_neg)) < 1e-6:
        fb = np.array([0.0, -1.0, 0.0]) if abs(z_ax[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
        y_neg = fb - float(np.dot(fb, z_ax)) * z_ax
    y_ax = -_norm(y_neg)  # local -Y faces forward!
    x_ax = np.cross(y_ax, z_ax)
    return np.stack([x_ax, y_ax, z_ax], axis=1)  # columns are local X, Y, Z in world/parent space


def mat3_to_euler_xyz(R: np.ndarray) -> Tuple[float, float, float]:
    """Convert 3x3 proper rotation matrix to intrinsic XYZ Euler angles (radians)."""
    sy = -float(R[2, 0])
    sy = max(-1.0, min(1.0, sy))
    cy = math.sqrt(max(0.0, 1.0 - sy * sy))
    if cy > 1e-6:
        rx = math.atan2(float(R[2, 1]), float(R[2, 2]))
        ry = math.asin(sy)
        rz = math.atan2(float(R[1, 0]), float(R[0, 0]))
    else:
        rx = math.atan2(-float(R[1, 2]), float(R[1, 1]))
        ry = math.asin(sy)
        rz = 0.0
    return (rx, ry, rz)


def apply_ik_chain_world(
    root_pos: np.ndarray,
    target_pos: np.ndarray,
    L1: float,
    L2: float,
    pole_dir: np.ndarray,
    parent_rot_w: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (R1_local, R2_local, mid_world, end_world) for a constant-length 2-bone chain."""
    mid_w, end_w = solve_two_bone_ik(root_pos, target_pos, L1, L2, pole_dir)
    R1_w = basis_from_aim(mid_w - root_pos, pole_dir)
    R2_w = basis_from_aim(end_w - mid_w, pole_dir)
    R1_loc = parent_rot_w.T @ R1_w
    R2_loc = R1_w.T @ R2_w
    return R1_loc, R2_loc, mid_w, end_w


def rot_x(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def rot_y(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def rot_z(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def euler_xyz_mat(rx: float, ry: float, rz: float) -> np.ndarray:
    return rot_z(rz) @ rot_y(ry) @ rot_x(rx)
