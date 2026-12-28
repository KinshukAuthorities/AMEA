"""Biomechanically grounded Walk & Sprint generator with explicit world-locked stance feet (ZERO ice-skating!).

Produces per-frame world-space pelvis position/rotation, counter-rotated chest/head,
exact IK foot world targets with heel-strike -> flat -> toe-push ankle roll, and pumping elbow-bent arms.
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple
import numpy as np


def _sstep(u: float) -> float:
    c = max(0.0, min(1.0, u))
    return c * c * (3.0 - 2.0 * c)


def plan_grounded_gait(
    *,
    mode: str = "walk",
    start_xy: Tuple[float, float] = (0.0, 0.0),
    heading_rad: float = 0.0,
    steps: int = 4,
    frames_per_step: int = 12,
    fps: float = 24.0,
    hip_height: float = 0.96,
    stance_half_width: float = 0.125,
    stride_length: float | None = None,
    step_lift: float | None = None,
) -> Dict[str, np.ndarray]:
    """Generate a complete grounded walk or ballistic sprint trajectory with zero stance-foot drift.

    World forward convention: character faces local -Y, so heading_rad=0 marches along (0, -1).
    Returns dict of arrays indexed by frame [0..total_frames-1].
    """
    is_sprint = (mode == "sprint")
    L_step = float(stride_length if stride_length is not None else (1.18 if is_sprint else 0.64))
    lift_h = float(step_lift if step_lift is not None else (0.34 if is_sprint else 0.13))
    duty = 0.36 if is_sprint else 0.62  # sprint has real airborne flight phase!
    fwd = np.array([math.sin(heading_rad), -math.cos(heading_rad), 0.0], dtype=np.float64)
    right = np.array([math.cos(heading_rad), math.sin(heading_rad), 0.0], dtype=np.float64)  # +X = character Left
    origin = np.array([start_xy[0], start_xy[1], 0.0], dtype=np.float64)

    total_f = int(steps * frames_per_step) + 1
    frames = np.arange(1, total_f + 1, dtype=np.float64)

    # Precompute discrete footfall placements along forward line (strictly alternating L / R!)
    # Each foot holds EXACT world XY during stance!
    # step_k places foot (L if k even else R) at progress s_k
    events: Dict[str, List[Tuple[float, float, np.ndarray]]] = {"L": [], "R": []}
    init_l = origin + right * stance_half_width
    init_r = origin - right * stance_half_width
    events["L"].append((-100.0, 0.0, init_l))
    events["R"].append((-100.0, frames_per_step * 0.5, init_r))

    for k in range(steps + 2):
        side = "L" if (k % 2 == 0) else "R"
        sg = 1.0 if side == "L" else -1.0
        s_pos = (k + 0.5) * L_step
        f_land = (k + 1) * frames_per_step - (0.5 * frames_per_step if side == "R" and k == 0 else 0.0)
        # Clean even alternating landing times
        f_land = (k + 0.5) * frames_per_step
        f_off = f_land + duty * frames_per_step * 2.0
        pos = origin + fwd * s_pos + right * (sg * stance_half_width * (0.72 if is_sprint else 0.92))
        events[side].append((f_land, f_off, pos))

    def eval_foot(side: str, fr: float) -> Tuple[np.ndarray, float, float]:
        """Return (world_ankle_pos, foot_pitch_rad, is_planted)."""
        ev = events[side]
        # Stance check
        for (fl, fo, p) in ev:
            if fl <= fr <= fo:
                u_st = (fr - fl) / max(1e-5, fo - fl)
                # Heel-strike (+18° toe up) -> flat (0°) -> toe-push (-26° heel up)!
                if u_st < 0.16:
                    pit = math.radians((18.0 if not is_sprint else 6.0) * (1.0 - u_st / 0.16))
                elif u_st > 0.72:
                    pit = math.radians((-32.0 if is_sprint else -22.0) * ((u_st - 0.72) / 0.28))
                else:
                    pit = 0.0
                return p.copy(), pit, 1.0
        # Swing phase between previous lift-off and next landing
        prev_ev, next_ev = ev[0], ev[-1]
        for i in range(len(ev) - 1):
            if ev[i][1] < fr < ev[i + 1][0]:
                prev_ev, next_ev = ev[i], ev[i + 1]
                break
        span = max(1e-5, next_ev[0] - prev_ev[1])
        u = max(0.0, min(1.0, (fr - prev_ev[1]) / span))
        s = _sstep(u)
        pos = prev_ev[2] * (1.0 - s) + next_ev[2] * s
        # Asymmetric ballistic swing arc (snaps quickly forward, peaks early on sprint!)
        arc = math.sin(u * math.pi) ** (0.85 if is_sprint else 1.05)
        pos[2] = lift_h * arc
        pit = math.radians(-28.0 * (1.0 - u) + (18.0 if not is_sprint else -8.0) * u)
        return pos, pit, 0.0

    pel_pos = np.zeros((total_f, 3), dtype=np.float64)
    pel_rot = np.zeros((total_f, 3), dtype=np.float64)  # (pitch, roll, yaw) rad
    chest_rot = np.zeros((total_f, 3), dtype=np.float64)
    foot_l = np.zeros((total_f, 3), dtype=np.float64)
    foot_r = np.zeros((total_f, 3), dtype=np.float64)
    foot_pit_l = np.zeros(total_f, dtype=np.float64)
    foot_pit_r = np.zeros(total_f, dtype=np.float64)
    planted_l = np.zeros(total_f, dtype=np.float64)
    planted_r = np.zeros(total_f, dtype=np.float64)
    arm_swing_l = np.zeros(total_f, dtype=np.float64)
    arm_swing_r = np.zeros(total_f, dtype=np.float64)

    for i, fr in enumerate(frames):
        # Continuous forward travel synced EXACTLY to footfall stride rate!
        u_step = fr / float(frames_per_step)
        s_pel = u_step * L_step
        phase = u_step * math.pi  # 1 full stride cycle = 2 steps = 2π

        pl, pitl, st_l = eval_foot("L", fr)
        pr, pitr, st_r = eval_foot("R", fr)
        foot_l[i], foot_pit_l[i], planted_l[i] = pl, pitl, st_l
        foot_r[i], foot_pit_r[i], planted_r[i] = pr, pitr, st_r

        # Double-frequency COM bob: LOW on contact absorb, HIGH on passing/flight!
        if is_sprint:
            bob = -0.11 + 0.085 * math.sin(phase * 2.0 - math.pi * 0.35)
            lat = 0.032 * math.sin(phase)
            lean_fwd = math.radians(28.0 + 3.5 * math.sin(phase * 2.0))
            pel_roll = math.radians(6.5 * math.sin(phase))
            pel_yaw = math.radians(14.0 * math.cos(phase))
            ch_yaw = math.radians(-22.0 * math.cos(phase))
            ch_pitch = math.radians(10.0)
            arm_amp = 68.0
        else:
            bob = -0.045 + 0.040 * math.sin(phase * 2.0 - math.pi * 0.5)
            lat = 0.042 * math.sin(phase)
            lean_fwd = math.radians(5.5)
            pel_roll = math.radians(5.0 * math.sin(phase))
            pel_yaw = math.radians(9.0 * math.cos(phase))
            ch_yaw = math.radians(-13.0 * math.cos(phase))
            ch_pitch = math.radians(2.0)
            arm_amp = 36.0

        pel_pos[i] = origin + fwd * s_pel + right * lat + np.array([0.0, 0.0, hip_height + bob])
        pel_rot[i] = (lean_fwd, pel_roll, heading_rad + pel_yaw)
        chest_rot[i] = (ch_pitch, -pel_roll * 0.72, ch_yaw)
        # Opposite arm-leg swing (Left arm swings forward with Right leg!)
        arm_swing_l[i] = math.radians(-arm_amp * math.sin(phase))
        arm_swing_r[i] = math.radians(arm_amp * math.sin(phase))

    return {
        "frames": frames,
        "pelvis_pos": pel_pos,
        "pelvis_rot": pel_rot,
        "chest_rot": chest_rot,
        "foot_L": foot_l,
        "foot_R": foot_r,
        "foot_pitch_L": foot_pit_l,
        "foot_pitch_R": foot_pit_r,
        "planted_L": planted_l,
        "planted_R": planted_r,
        "arm_swing_L": arm_swing_l,
        "arm_swing_R": arm_swing_r,
    }
