"""Pure-NumPy parkour locomotion & pendulum physics helpers (usable inside or outside Blender)."""
from __future__ import annotations

import math
from typing import Dict, Sequence, Tuple

import numpy as np


def sample_sprint_segment(
    f_arr: np.ndarray,
    f0: int,
    f1: int,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z_roof: float,
    fz_off: float,
    *,
    half_stride_f: float = 6.2,
    lift_m: float = 0.42,
    stance_half_width: float = 0.14,
) -> Dict[str, np.ndarray]:
    """Generate alternating zero-slip grounded sprint strides between [f0, f1] along a line path."""
    f = np.asarray(f_arr, dtype=np.float64)
    n = len(f)
    out = {
        k: np.zeros(n, dtype=np.float64)
        for k in ("flx", "fly", "flz", "frx", "fry", "frz", "hip_bob", "twist", "pitch", "l_fwd", "l_up", "r_fwd", "r_up")
    }
    dur = max(1.0, float(f1 - f0))

    def _x_at(u: float) -> float:
        return x0 + (x1 - x0) * u

    def _y_at(u: float) -> float:
        return y0 + (y1 - y0) * u

    for i, fv in enumerate(f):
        if fv < f0 or fv > f1:
            continue
        t_rel = fv - f0
        k = int(math.floor(t_rel / half_stride_f))
        p = (t_rel - k * half_stride_f) / half_stride_f
        l_stance = (k % 2 == 0)

        u_plant = min(1.0, ((k + 0.5) * half_stride_f) / dur)
        st_x = _x_at(u_plant)
        st_y = _y_at(u_plant)
        u_sw0 = max(0.0, ((k - 0.5) * half_stride_f) / dur)
        u_sw1 = min(1.0, ((k + 1.5) * half_stride_f) / dur)
        sw_x = _x_at(u_sw0) * (1.0 - p) + _x_at(u_sw1) * p
        sw_y = _y_at(u_sw0) * (1.0 - p) + _y_at(u_sw1) * p
        sw_lift = (math.sin(p * math.pi) ** 0.85) * float(lift_m)

        if l_stance:
            out["flx"][i], out["fly"][i], out["flz"][i] = st_x - stance_half_width, st_y, z_roof + fz_off
            out["frx"][i], out["fry"][i], out["frz"][i] = sw_x + stance_half_width, sw_y, z_roof + fz_off + sw_lift
            arm_sgn = 1.0
        else:
            out["frx"][i], out["fry"][i], out["frz"][i] = st_x + stance_half_width, st_y, z_roof + fz_off
            out["flx"][i], out["fly"][i], out["flz"][i] = sw_x - stance_half_width, sw_y, z_roof + fz_off + sw_lift
            arm_sgn = -1.0

        out["hip_bob"][i] = -0.045 * math.cos(p * math.pi * 2.0)
        out["twist"][i] = 17.0 * arm_sgn * math.sin((p - 0.5) * math.pi)
        out["pitch"][i] = 28.0 + 4.0 * math.sin(p * math.pi)
        swing = math.sin((p - 0.5) * math.pi) * arm_sgn
        out["r_fwd"][i] = 0.24 + 0.34 * swing
        out["l_fwd"][i] = 0.24 - 0.34 * swing
        out["r_up"][i] = 0.22 + 0.14 * max(0.0, swing)
        out["l_up"][i] = 0.22 + 0.14 * max(0.0, -swing)
    return out


def blend_sprint_into_track(
    f_arr: np.ndarray,
    track: Dict[str, np.ndarray],
    sprint: Dict[str, np.ndarray],
    f0: int,
    f1: int,
    *,
    fade_frames: float = 3.0,
    foot_half_width: float = 0.16,
) -> None:
    """Smoothly cross-fade a grounded sprint cycle onto an existing continuous `Clip` track."""
    for i, fv in enumerate(f_arr):
        if f0 <= fv <= f1:
            w = min(1.0, (fv - f0) / fade_frames, (f1 - fv) / fade_frames)
            xc = float(track["rx"][i])
            track["fl_x"][i] = track["fl_x"][i] * (1.0 - w) + (xc - foot_half_width) * w
            track["fl_y"][i] = track["fl_y"][i] * (1.0 - w) + sprint["fly"][i] * w
            track["fl_z"][i] = track["fl_z"][i] * (1.0 - w) + sprint["flz"][i] * w
            track["fr_x"][i] = track["fr_x"][i] * (1.0 - w) + (xc + foot_half_width) * w
            track["fr_y"][i] = track["fr_y"][i] * (1.0 - w) + sprint["fry"][i] * w
            track["fr_z"][i] = track["fr_z"][i] * (1.0 - w) + sprint["frz"][i] * w
            track["rz"][i] = track["rz"][i] + sprint["hip_bob"][i] * w
            track["twist"][i] = track["twist"][i] * (1.0 - w) + sprint["twist"][i] * w
            track["pitch"][i] = track["pitch"][i] * (1.0 - w) + sprint["pitch"][i] * w
            track["lh_fwd"][i] = track["lh_fwd"][i] * (1.0 - w) + sprint["l_fwd"][i] * w
            track["rh_fwd"][i] = track["rh_fwd"][i] * (1.0 - w) + sprint["r_fwd"][i] * w
            track["lh_up"][i] = track["lh_up"][i] * (1.0 - w) + sprint["l_up"][i] * w
            track["rh_up"][i] = track["rh_up"][i] * (1.0 - w) + sprint["r_up"][i] * w


def sample_pendulum_swing(
    anchor: Sequence[float],
    frame_val: float,
    f_start: float,
    f_end: float,
    *,
    start_len: float = 6.35,
    pullup_frac: float = 0.56,
    pullup_start: float = 0.36,
    theta_deg_fn=None,
    max_y: float | None = None,
    hang_drop_start: float = 0.74,
    hang_drop_pull: float = 0.24,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], float]:
    """Compute `(grip_xyz, hip_xyz, rope_len)` along a damped/shortening pendulum rope arc."""
    dur = max(1e-3, float(f_end - f_start))
    u = max(0.0, min(1.0, (float(frame_val) - float(f_start)) / dur))
    r_len = float(start_len) * (1.0 - float(pullup_frac) * max(0.0, (u - pullup_start) / max(1e-3, 1.0 - pullup_start)) ** 1.15)
    if theta_deg_fn is not None:
        theta = math.radians(float(theta_deg_fn(u)))
    else:
        # Default grab -> forward wall-kick -> rebound -> vault-over swing profile
        if u <= 0.44:
            s = u / 0.44
            theta = math.radians(-16.0 + 30.0 * math.sin(s * math.pi * 0.5))
        elif u <= 0.68:
            s = (u - 0.44) / 0.24
            theta = math.radians(14.0 - 20.0 * math.sin(s * math.pi * 0.5))
        else:
            s = (u - 0.68) / 0.32
            theta = math.radians(-6.0 + 28.0 * (s * s * (3.0 - 2.0 * s)))
    gx = float(anchor[0]) + 0.08 * math.sin(u * math.pi * 2.0)
    gy = float(anchor[1]) + r_len * math.sin(theta)
    if max_y is not None:
        gy = min(float(max_y), gy)
    gz = float(anchor[2]) - r_len * math.cos(theta)
    drop = float(hang_drop_start) - float(hang_drop_pull) * max(0.0, (u - 0.62) / 0.38)
    hip_y = gy - 0.14 if max_y is None else min(float(max_y) - 0.23, gy - 0.14)
    return (gx, gy, gz), (gx, hip_y, gz - drop), r_len
