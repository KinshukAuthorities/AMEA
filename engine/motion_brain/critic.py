"""Quantitative Human-Realism & Athleticism Critic (catches 'granny runs', skating, pops & collisions!)."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence
import numpy as np

from .bvh_fk import CIDX
from engine.motion_lang.physics import BoxSDF
from engine.motion_lang.skeleton import BodyDims, segment_closest_points


def _axis_angle_twist_deg(a_vec: np.ndarray, b_vec: np.ndarray) -> float:
    a = a_vec[:2]
    b = b_vec[:2]
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na < 1e-5 or nb < 1e-5:
        return 0.0
    a, b = a / na, b / nb
    dot = max(-1.0, min(1.0, float(np.dot(a, b))))
    return math.degrees(math.acos(dot))


def audit_motion_realism(
    seq: np.ndarray,
    *,
    fps: float = 24.0,
    action: str = "generic",
    contacts: Optional[np.ndarray] = None,
    obstacles: Sequence[BoxSDF] = (),
    dims: Optional[BodyDims] = None,
) -> Dict[str, Any]:
    """Score human realism & athleticism objectively — grades `STUDIO`, `GOOD`, or `REJECT`!"""
    d = dims or BodyDims()
    n = seq.shape[0]
    dt = 1.0 / fps

    hips = seq[:, CIDX["hips"], :]
    fl = seq[:, CIDX["foot_L"], :]
    fr = seq[:, CIDX["foot_R"], :]
    hl = seq[:, CIDX["upper_leg_L"], :]
    hr = seq[:, CIDX["upper_leg_R"], :]
    kl = seq[:, CIDX["lower_leg_L"], :]
    kr = seq[:, CIDX["lower_leg_R"], :]

    leg_len = float(np.median(np.linalg.norm(kl - hl, axis=-1) + np.linalg.norm(fl - kl, axis=-1)))
    speed_xy = np.linalg.norm(np.diff(hips[:, :2], axis=0), axis=-1) / dt if n > 1 else np.zeros(1)
    foot_spread = np.linalg.norm(fl[:, :2] - fr[:, :2], axis=-1) / max(0.3, leg_len)
    heel_lift = float(max(np.percentile(fl[:, 2], 97), np.percentile(fr[:, 2], 97)))
    hip_z_range = float(np.max(hips[:, 2]) - np.min(hips[:, 2]))

    # Counter-rotation between pelvis and shoulders (real humans twist!)
    twists = [
        _axis_angle_twist_deg(hl[t] - hr[t], seq[t, CIDX["upper_arm_L"]] - seq[t, CIDX["upper_arm_R"]])
        for t in range(n)
    ]
    twist_p90 = float(np.percentile(twists, 90)) if twists else 0.0

    # Root-relative pop & true acceleration-glitch detector
    # (smooth martial-arts whip kicks hit ~11.8 m/s cleanly; real pops spike acceleration!)
    rel = seq - seq[:, CIDX["hips"]:CIDX["hips"] + 1, :]
    rel_vec = np.diff(rel, axis=0) if n > 1 else np.zeros((1, 21, 3))
    rel_step = np.linalg.norm(rel_vec, axis=-1)
    rel_accel = np.linalg.norm(np.diff(rel_vec, axis=0), axis=-1) if n > 2 else np.zeros((1, 21))
    root_step = np.linalg.norm(np.diff(hips, axis=0), axis=-1) if n > 1 else np.zeros(1)
    max_pop = float(np.max(rel_step))
    max_accel_spike = float(np.max(rel_accel))
    max_root_pop = float(np.max(root_step))

    # Stance foot slip
    max_slip = 0.0
    if contacts is not None:
        for si, fi in ((0, CIDX["foot_L"]), (1, CIDX["foot_R"])):
            t = 0
            while t < n:
                if not contacts[t, si]:
                    t += 1
                    continue
                t0 = t
                while t < n and contacts[t, si]:
                    t += 1
                if t - t0 >= 3:
                    seg = seq[t0:t, fi, :2]
                    slip = float(np.max(np.linalg.norm(seg - seg[0], axis=-1)))
                    if slip > max_slip:
                        max_slip = slip

    # Self-collision leg penetrations + obstacle SDF penetrations + floor check
    leg_pen = 0
    obs_pen = 0
    floor_pen = 0
    for t in range(n):
        _, _, d_sh = segment_closest_points(kl[t], fl[t], kr[t], fr[t])
        _, _, d_th = segment_closest_points(hl[t], kl[t], hr[t], kr[t])
        if d_sh < 2 * d.r_shin * 0.72 or d_th < 2 * d.r_thigh * 0.72:
            leg_pen += 1
        if min(float(fl[t, 2]), float(fr[t, 2])) < 0.025:
            floor_pen += 1
        for ob in obstacles:
            if any(ob.signed_distance(seq[t, CIDX[k]]) < 0.015 for k in ("head", "chest", "hips", "foot_L", "foot_R")):
                obs_pen += 1
                break

    reasons: List[str] = []
    act = action.lower()
    is_explosive = act in ("kick", "punch", "slash", "strike", "attack", "combo", "aerial_combo", "roll")
    pop_reject_lim = 0.56 if is_explosive else 0.48
    glitch_spike = (max_pop > 0.44 and max_accel_spike > 0.34)
    if max_pop > pop_reject_lim or max_root_pop > 0.45 or glitch_spike:
        reasons.append(f"frame_pop:rel={max_pop:.3f}m,acc={max_accel_spike:.3f}m,root={max_root_pop:.3f}m")
    if leg_pen > max(0, int(0.03 * n)):
        reasons.append(f"leg_collision:{leg_pen}f")
    if obs_pen > 0:
        reasons.append(f"obstacle_collision:{obs_pen}f")
    if floor_pen > max(0, int(0.02 * n)):
        reasons.append(f"floor_penetration:{floor_pen}f")
    if act in ("sprint", "dash"):
        if float(np.percentile(foot_spread, 95)) < 0.95:
            reasons.append(f"timid_stride_ratio:{float(np.percentile(foot_spread, 95)):.2f}")
        if heel_lift < 0.24:
            reasons.append(f"low_heel_recovery:{heel_lift:.2f}m")
        if float(np.mean(speed_xy)) < 1.8:
            reasons.append(f"slow_sprint:{float(np.mean(speed_xy)):.2f}mps")
    elif act in ("jump", "vault", "obstacles", "aerial_combo", "wall_slide"):
        if hip_z_range < 0.28:
            reasons.append(f"flat_jump:{hip_z_range:.2f}m")

    if not reasons:
        # Martial-arts whip kicks/slashes/rolls/aerials legitimately reach ~10-12 m/s (~0.50 m/f at 24 fps)
        pop_studio_lim = 0.52 if act in ("kick", "punch", "slash", "strike", "attack", "combo", "aerial_combo", "roll", "wall_slide", "layered") else 0.40
        min_twist = 3.0 if act in ("wall_slide", "roll") else 8.0
        grade = "STUDIO" if (twist_p90 >= min_twist and max_slip <= 0.06 and max_pop <= pop_studio_lim) else "GOOD"
    else:
        grade = "REJECT" if any(k in r for r in reasons for k in ("frame_pop", "obstacle_collision", "timid_stride", "flat_jump")) else "GOOD"

    return {
        "grade": grade,
        "reasons": reasons,
        "frames": n,
        "mean_speed_mps": round(float(np.mean(speed_xy)), 3),
        "peak_speed_mps": round(float(np.percentile(speed_xy, 95)), 3),
        "stride_split_ratio_p95": round(float(np.percentile(foot_spread, 95)), 3),
        "heel_recovery_lift_m": round(heel_lift, 3),
        "hip_z_range_m": round(hip_z_range, 3),
        "pelvis_chest_twist_p90_deg": round(twist_p90, 2),
        "max_stance_foot_slip_m": round(max_slip, 4),
        "max_frame_pop_m": round(max_pop, 4),
        "max_accel_spike_m": round(max_accel_spike, 4),
        "max_root_pop_m": round(max_root_pop, 4),
        "leg_penetration_frames": leg_pen,
        "obstacle_penetration_frames": obs_pen,
        "floor_penetration_frames": floor_pen,
    }
