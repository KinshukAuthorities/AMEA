"""Sakuga anime fighting animation engine: asymmetric snap curves, hitstop, kinetic chain & target-locked contacts.

Designed specifically to eliminate floaty, constant-speed 'slop' fighting:
  - Slow deep coiled anticipation (hips loaded, shoulder retracted)
  - 1-to-2 frame explosive snap covering ~80% of the strike arc
  - 3-to-5 frame vibrating HITSTOP freeze right on impact
  - Elastic overshoot & grounded follow-through recovery
  - Exact world-space target coordinates (attacker fist/kick PHYSICALLY reaches defender guard/head!)
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple
import numpy as np


def anime_snap_curve(
    frames: np.ndarray,
    f_start: float,
    f_coil: float,
    f_hit: float,
    f_hold_end: float,
    f_recover: float,
    *,
    antic_val: float = -0.22,
    overshoot_val: float = 1.06,
    hitstop_jitter: float = 0.018,
) -> np.ndarray:
    """Return snappy [0..1] Sakuga strike envelope (coil -> 1-2f lightning snap -> HITSTOP freeze -> recover!)."""
    out = np.zeros_like(frames, dtype=np.float64)
    for i, fr in enumerate(frames):
        if fr <= f_start or fr >= f_recover:
            out[i] = 0.0
        elif fr < f_coil:
            u = (fr - f_start) / max(1e-5, f_coil - f_start)
            # Slow ease-in coil back into deep anticipation!
            out[i] = antic_val * (u * u * (3.0 - 2.0 * u))
        elif fr < f_hit:
            u = (fr - f_coil) / max(1e-5, f_hit - f_coil)
            # Explosive cubic acceleration snapping into impact!
            out[i] = antic_val + (overshoot_val - antic_val) * (u ** 0.42)
        elif fr <= f_hold_end:
            # HITSTOP impact freeze with razor-tight alternating vibration!
            jit = hitstop_jitter * (1.0 if int(round(fr)) % 2 == 0 else -1.0)
            out[i] = 1.0 + jit
        else:
            u = (fr - f_hold_end) / max(1e-5, f_recover - f_hold_end)
            # Snappy settle-out recovery
            s = u * u * (3.0 - 2.0 * u)
            out[i] = 1.0 * (1.0 - s)
    return out


def kinetic_chain_strike(
    frames: np.ndarray,
    *,
    f_start: float,
    f_hit: float,
    hitstop_frames: int = 4,
    recover_frames: int = 12,
    stance_hip: np.ndarray,
    impact_world: np.ndarray,
    coil_offset: np.ndarray,
    is_kick: bool = False,
) -> Dict[str, np.ndarray]:
    """Build pelvis->chest->hand/foot kinetic-chain strike curves synced to an EXACT 3D impact point.

    Pelvis rotates & lunges 2 frames ahead of chest, chest leads the limb by 1 frame -> authentic martial-arts whip!
    """
    f_coil = f_start + max(4.0, (f_hit - f_start) * 0.68)
    f_hold_end = f_hit + float(hitstop_frames)
    f_recover = f_hold_end + float(recover_frames)

    env_hip = anime_snap_curve(frames, f_start, f_coil - 2.0, f_hit - 1.5, f_hold_end, f_recover, antic_val=-0.25)
    env_chest = anime_snap_curve(frames, f_start, f_coil - 1.0, f_hit - 0.5, f_hold_end, f_recover, antic_val=-0.28)
    env_limb = anime_snap_curve(frames, f_start, f_coil, f_hit, f_hold_end, f_recover, antic_val=-0.24, hitstop_jitter=0.025)

    n = len(frames)
    limb_target = np.zeros((n, 3), dtype=np.float64)
    pel_shift = np.zeros((n, 3), dtype=np.float64)
    rest_pt = stance_hip + coil_offset * 0.35
    dir_vec = impact_world - stance_hip
    dir_len = float(np.linalg.norm(dir_vec))
    fwd_u = dir_vec / max(dir_len, 1e-6)
    lunge_dist = 0.24 if is_kick else 0.30

    for i in range(n):
        w_l = env_limb[i]
        # During anticipation (w_l < 0), retract hand/foot tightly back to coil chamber!
        if w_l < 0.0:
            t_neg = min(1.0, -w_l / 0.28)
            limb_target[i] = rest_pt + coil_offset * t_neg
        else:
            limb_target[i] = rest_pt + (impact_world - rest_pt) * min(1.08, w_l)
        pel_shift[i] = fwd_u * (lunge_dist * env_hip[i])

    return {
        "env_hip": env_hip,
        "env_chest": env_chest,
        "env_limb": env_limb,
        "pelvis_shift": pel_shift,
        "limb_target": limb_target,
        "hitstop_mask": ((frames >= f_hit) & (frames <= f_hold_end)).astype(np.float64),
        "smear_mask": ((frames >= f_coil) & (frames < f_hit)).astype(np.float64),
    }


def generate_flurry_targets(
    frames: np.ndarray,
    *,
    f_start: float,
    f_end: float,
    base_pos: np.ndarray,
    impact_center: np.ndarray,
    hits_per_sec: float = 12.0,
    fps: float = 24.0,
    spread: float = 0.22,
    seed: int = 7,
) -> Dict[str, np.ndarray]:
    """Generate rapid alternating DBS/JJK-style punch flurry targets + multi-fist afterimage offsets."""
    rng = np.random.default_rng(seed)
    n = len(frames)
    tgt_l = np.tile(base_pos + np.array([0.22, -0.26, 0.24]), (n, 1))
    tgt_r = np.tile(base_pos + np.array([-0.22, -0.26, 0.24]), (n, 1))
    active = np.zeros(n, dtype=np.float64)

    period = fps / max(1.0, hits_per_sec)
    hit_frames = np.arange(f_start + 2.0, f_end, period)
    for k, hf in enumerate(hit_frames):
        is_r = (k % 2 == 0)
        off = np.array([float(rng.uniform(-spread, spread)), float(rng.uniform(-0.08, 0.08)), float(rng.uniform(-spread * 0.7, spread))])
        hit_pt = impact_center + off
        coil_pt = base_pos + np.array([-0.18 if is_r else 0.18, 0.16, 0.18])
        for i, fr in enumerate(frames):
            if hf - period <= fr <= hf + period * 0.45:
                u = (fr - (hf - period)) / (period * 1.45)
                pulse = math.sin(max(0.0, min(1.0, u)) * math.pi) ** 0.55
                arr = tgt_r if is_r else tgt_l
                arr[i] = coil_pt + (hit_pt - coil_pt) * pulse
                active[i] = 1.0
    return {"target_L": tgt_l, "target_R": tgt_r, "flurry_mask": active}


def reaction_recoil(
    frames: np.ndarray,
    *,
    f_hit: float,
    hitstop_frames: int = 4,
    recover_frames: int = 16,
    knockback_dir: np.ndarray,
    distance: float = 0.55,
) -> Dict[str, np.ndarray]:
    """Compute defender knockback skid, head snap, and torso bend synced to exact impact frame."""
    kb = np.asarray(knockback_dir, dtype=np.float64)
    kb /= max(float(np.linalg.norm(kb)), 1e-6)
    env = anime_snap_curve(frames, f_hit - 0.5, f_hit, f_hit + 0.5, f_hit + hitstop_frames, f_hit + hitstop_frames + recover_frames,
                           antic_val=0.0, overshoot_val=1.08, hitstop_jitter=0.03)
    # Skid settles out without bouncing all the way back to zero!
    n = len(frames)
    skid = np.zeros((n, 3), dtype=np.float64)
    for i, fr in enumerate(frames):
        if fr < f_hit:
            skid[i] = 0.0
        elif fr <= f_hit + hitstop_frames:
            skid[i] = kb * (0.08 + 0.025 * (1.0 if int(round(fr)) % 2 == 0 else -1.0))
        else:
            u = min(1.0, (fr - (f_hit + hitstop_frames)) / max(1.0, float(recover_frames)))
            ease = 1.0 - (1.0 - u) ** 2.6
            skid[i] = kb * (0.08 + (distance - 0.08) * ease)
    return {"recoil_env": env, "skid_pos": skid, "head_whip_deg": 38.0 * env, "torso_bend_deg": 24.0 * env}
