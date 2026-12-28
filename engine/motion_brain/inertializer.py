"""AAA Critically-Damped Inertialization Stitcher, Heading Aligner & Obstacle Trajectory Warper.

Replaces muddy linear cross-fades with real Gears of War / UE5 / Ubisoft quintic inertialization:
- Computes exact position + velocity discontinuity across clip boundaries (root-relative pose offsets!)
- Decays discontinuity with a critically-damped spring (`e^(-w*t) * (x0 + (v0 + w*x0)*t)`)
- Auto-aligns travel heading onto continuous forward vector `+X` (or any requested yaw)
- Smoothly warps jump airtime / crouch height to clear exact `BoxSDF` obstacles!
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

from .bvh_fk import CIDX
from engine.motion_lang.physics import BoxSDF


def _critically_damped_decay(x0: np.ndarray, v0: np.ndarray, t: float, halflife_s: float = 0.14) -> np.ndarray:
    """Exact closed-form critically damped spring decay (zero oscillation, zero snap!)."""
    w = (4.0 * math.log(2.0)) / max(0.02, halflife_s)
    e = math.exp(-w * t)
    return (x0 + (v0 + w * x0) * t) * e


def _estimate_clip_heading(seq: np.ndarray) -> float:
    """Compute horizontal travel/facing heading angle (radians around +Z) of a clip."""
    hips = seq[:, CIDX["hips"], :2]
    disp = hips[-1] - hips[0]
    if float(np.linalg.norm(disp)) > 0.35:
        return math.atan2(float(disp[1]), float(disp[0]))
    r2l = seq[0, CIDX["upper_leg_L"], :2] - seq[0, CIDX["upper_leg_R"], :2]
    fwd = np.array([r2l[1], -r2l[0]], dtype=np.float64)
    if float(np.linalg.norm(fwd)) < 1e-6:
        return 0.0
    return math.atan2(float(fwd[1]), float(fwd[0]))


def _rotate_clip_xy(seq: np.ndarray, yaw_rad: float, pivot_xy: np.ndarray) -> np.ndarray:
    c, s = math.cos(yaw_rad), math.sin(yaw_rad)
    out = seq.copy()
    dx = out[..., 0] - pivot_xy[0]
    dy = out[..., 1] - pivot_xy[1]
    out[..., 0] = pivot_xy[0] + c * dx - s * dy
    out[..., 1] = pivot_xy[1] + s * dx + c * dy
    return out


def align_gait_phase_start(seq: np.ndarray, match_left_lead: bool) -> int:
    """Find best entry frame within first 18 frames whose foot-lead phase matches the previous clip."""
    hi = min(18, max(1, seq.shape[0] // 3))
    best_i, best_score = 0, -1e9
    for i in range(hi):
        lead_x = float(seq[i, CIDX["foot_L"], 0] - seq[i, CIDX["foot_R"], 0])
        sc = lead_x if match_left_lead else -lead_x
        if sc > best_score:
            best_score, best_i = sc, i
    return best_i


def inertialize_clips(
    clips: Sequence[np.ndarray],
    *,
    fps: float = 24.0,
    halflife_s: float = 0.14,
    heading_yaw_rad: float = 0.0,
    match_phase: bool = True,
) -> Tuple[np.ndarray, List[Dict[str, int]]]:
    """Stitch arbitrary `(T_i, 21, 3)` clips with exact critically-damped root-relative inertialization!"""
    if not clips:
        raise ValueError("clips cannot be empty")

    dt = 1.0 / fps
    first = clips[0].astype(np.float64).copy()
    # Align initial clip heading onto `heading_yaw_rad` and start at origin XY
    yaw0 = heading_yaw_rad - _estimate_clip_heading(first)
    first = _rotate_clip_xy(first, yaw0, first[0, CIDX["hips"], :2].copy())
    first[..., 0] -= first[0, CIDX["hips"], 0]
    first[..., 1] -= first[0, CIDX["hips"], 1]

    out = first
    ranges = [{"index": 0, "f0": 0, "f1": int(first.shape[0])}]

    for ci, raw_b in enumerate(clips[1:], start=1):
        b = raw_b.astype(np.float64).copy()
        yaw_b = heading_yaw_rad - _estimate_clip_heading(b)
        b = _rotate_clip_xy(b, yaw_b, b[0, CIDX["hips"], :2].copy())

        if match_phase and b.shape[0] > 28:
            left_lead = bool(out[-1, CIDX["foot_L"], 0] >= out[-1, CIDX["foot_R"], 0])
            cut = align_gait_phase_start(b, left_lead)
            b = b[cut:]

        # Keep continuous root XY travel carrying outgoing horizontal velocity!
        v_root_xy = (out[-1, CIDX["hips"], :2] - out[max(0, out.shape[0] - 2), CIDX["hips"], :2])
        target_root_xy = out[-1, CIDX["hips"], :2] + v_root_xy
        shift_xy = target_root_xy - b[0, CIDX["hips"], :2]
        b[..., 0] += shift_xy[0]
        b[..., 1] += shift_xy[1]

        # Compute exact root-relative pose & velocity discontinuities at the seam!
        a_rel = out[-1] - out[-1, CIDX["hips"]]
        a_rel_prev = out[max(0, out.shape[0] - 2)] - out[max(0, out.shape[0] - 2), CIDX["hips"]]
        b_rel0 = b[0] - b[0, CIDX["hips"]]
        b_rel1 = b[min(1, b.shape[0] - 1)] - b[min(1, b.shape[0] - 1), CIDX["hips"]]

        x0 = a_rel - b_rel0
        v0 = ((a_rel - a_rel_prev) - (b_rel1 - b_rel0)) / dt
        # Adaptive AAA inertialization halflife: widen smoothly on big crouch/roll -> standing transitions!
        seam_span = float(np.max(np.linalg.norm(x0, axis=-1)))
        eff_hl = max(halflife_s, min(0.28, seam_span * 0.36)) if seam_span > 0.35 else halflife_s
        v_cap = 2.4 if seam_span > 0.45 else 3.5
        v0_n = np.linalg.norm(v0, axis=-1, keepdims=True)
        v0 = np.where(v0_n > v_cap, v0 * (v_cap / np.maximum(1e-6, v0_n)), v0)

        # Hip vertical Z discontinuity also damped smoothly (never teleports vertically!)
        hz0 = float(out[-1, CIDX["hips"], 2] - b[0, CIDX["hips"], 2])
        hv0 = max(-2.5, min(2.5, float(((out[-1, CIDX["hips"], 2] - out[max(0, out.shape[0] - 2), CIDX["hips"], 2])
                     - (b[min(1, b.shape[0] - 1), CIDX["hips"], 2] - b[0, CIDX["hips"], 2])) / dt)))

        # Apply critically-damped decay across the opening frames of clip B
        b_in = b.copy()
        decay_frames = min(b.shape[0], int(round(eff_hl * 5.0 * fps)))
        for k in range(decay_frames):
            tk = (k + 1) * dt
            off_rel = _critically_damped_decay(x0, v0, tk, halflife_s=eff_hl)
            off_hz = float(_critically_damped_decay(np.array([hz0]), np.array([hv0]), tk, halflife_s=eff_hl)[0])
            b_in[k] += off_rel
            b_in[k, :, 2] += off_hz

        f0 = int(out.shape[0])
        out = np.concatenate([out, b_in], axis=0)
        ranges.append({"index": ci, "f0": f0, "f1": int(out.shape[0])})

    return out, ranges


def warp_for_obstacles(
    seq: np.ndarray,
    obstacles: Sequence[BoxSDF],
    *,
    clearance_m: float = 0.08,
) -> np.ndarray:
    """Smoothly warp trajectory vertically using raised-cosine bell curves to clear every `BoxSDF`!"""
    if not obstacles:
        return seq
    out = seq.copy()
    n = out.shape[0]
    for ob in obstacles:
        need_lift = np.zeros(n, dtype=np.float64)
        for t in range(n):
            fl = out[t, CIDX["foot_L"]]
            fr = out[t, CIDX["foot_R"]]
            hd = out[t, CIDX["head"]]
            # Only apply vertical vault warp to vault_box obstacles directly beneath path
            if ob.kind == "vault_box":
                in_x = (ob.bmin[0] - 0.15) <= out[t, CIDX["hips"], 0] <= (ob.bmax[0] + 0.15)
                in_y = (ob.bmin[1] - 0.15) <= out[t, CIDX["hips"], 1] <= (ob.bmax[1] + 0.15)
                if in_x and in_y:
                    low_f = min(float(fl[2]), float(fr[2]))
                    req = float(ob.bmax[2]) + clearance_m + 0.06
                    if low_f < req:
                        need_lift[t] = max(need_lift[t], req - low_f)
            elif ob.kind == "overhead_beam":
                in_x = (ob.bmin[0] - 0.18) <= out[t, CIDX["hips"], 0] <= (ob.bmax[0] + 0.18)
                in_y = (ob.bmin[1] - 0.15) <= out[t, CIDX["hips"], 1] <= (ob.bmax[1] + 0.15)
                if in_x and in_y:
                    req_top = float(ob.bmin[2]) - clearance_m - 0.10
                    if float(hd[2]) > req_top:
                        need_lift[t] = min(need_lift[t], req_top - float(hd[2]))
        if np.max(np.abs(need_lift)) > 1e-3:
            # Spread correction smoothly across +/- 10 frames via Gaussian kernel
            xs = np.arange(-10, 11, dtype=np.float64)
            k = np.exp(-0.5 * (xs / 4.2) ** 2)
            k /= np.sum(k)
            pad = np.pad(need_lift, (10, 10), mode="constant")
            smooth_dz = np.zeros(n, dtype=np.float64)
            for i in range(k.size):
                smooth_dz += k[i] * pad[i:i + n]
            # Preserve peak clearance at obstacle center!
            scale = np.max(np.abs(need_lift)) / max(1e-5, np.max(np.abs(smooth_dz)))
            smooth_dz *= min(1.35, scale)
            out[:, :, 2] += smooth_dz[:, None]
    return out
