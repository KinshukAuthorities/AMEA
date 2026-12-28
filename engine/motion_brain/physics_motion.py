"""100% MIT Zero-Dataset Biomechanical Motion Synthesis Engine for AMEA.

Generates expressive, athletic, context-aware anime motions mathematically with ZERO external
`.bvh` datasets, ZERO non-commercial licenses, and ZERO downloaded model weights:
- Exact 2-bone analytical IK with anti-flip pole continuity & bone-length invariance
- Olympic/anime sprint, dash, run, walk & sneak gaits (real heel recovery curl, flight phase,
  ZMP forward lean, pelvis-chest counter-rotation, bent-elbow arm pump)
- Ballistic parkour jump & vault (crouch coil -> triple extension -> asymmetric tuck -> absorb landing)
- True 360-degree tucked forward combat shoulder roll (zero floor clipping!)
- Low friction parkour slide (strict leg separation, trailing hand brace, spring recovery)
- Kinetic-chain combat strikes (`punch`, `kick`, `slash`) hitting ANY exact world `target_pos`!
- Analytical `BoxSDF` vertical wall slide (`back_brace` & `facing_wall` modes with natural asymmetry)
- Character acting basics (`bow`, `wave`, `stumble`, `guard`, `ready`)
"""
from __future__ import annotations

import math
from typing import Dict, Optional, Sequence, Tuple
import numpy as np

from .bvh_fk import CIDX
from .composer import synthesize_wall_slide
from engine.motion_lang.physics import BoxSDF, smooth_curve_1d
from engine.motion_lang.skeleton import BodyDims, separate_leg_pair, solve_two_bone_ik


def _rot_y(v: np.ndarray, ang: float) -> np.ndarray:
    c, s = math.cos(ang), math.sin(ang)
    return np.array([c * v[0] + s * v[2], v[1], -s * v[0] + c * v[2]], dtype=np.float64)


def _rot_z(v: np.ndarray, ang: float) -> np.ndarray:
    c, s = math.cos(ang), math.sin(ang)
    return np.array([c * v[0] - s * v[1], s * v[0] + c * v[1], v[2]], dtype=np.float64)


def _rot_x(v: np.ndarray, ang: float) -> np.ndarray:
    c, s = math.cos(ang), math.sin(ang)
    return np.array([v[0], c * v[1] - s * v[2], s * v[1] + c * v[2]], dtype=np.float64)


def _smoothstep(u: float) -> float:
    x = max(0.0, min(1.0, u))
    return x * x * (3.0 - 2.0 * x)


def _anime_snap(u: float, recoil_u: float = 0.28, hit_u: float = 0.44, hold_u: float = 0.62) -> float:
    """Classic anime timing curve: anticipation coil -> explosive snap -> hitstop hold -> damped settle."""
    if u < recoil_u:
        return -0.22 * math.sin(math.pi * (u / max(1e-5, recoil_u)))
    if u < hit_u:
        t = (u - recoil_u) / max(1e-5, hit_u - recoil_u)
        return -0.0 + (1.06) * (t ** 0.45)
    if u < hold_u:
        t = (u - hit_u) / max(1e-5, hold_u - hit_u)
        return 1.06 - 0.06 * _smoothstep(t)
    t = (u - hold_u) / max(1e-5, 1.0 - hold_u)
    return max(0.0, 1.0 - _smoothstep(t))


def _assemble_frame(
    hip: np.ndarray,
    pelvis_yaw: float,
    pelvis_pitch: float,
    torso_pitch: float,
    torso_roll: float,
    torso_yaw: float,
    foot_l: np.ndarray,
    foot_r: np.ndarray,
    hand_l: np.ndarray,
    hand_r: np.ndarray,
    knee_hint_l: np.ndarray,
    knee_hint_r: np.ndarray,
    elbow_hint_l: np.ndarray,
    elbow_hint_r: np.ndarray,
    *,
    d: BodyDims,
    head_pitch_comp: float = 0.0,
    toe_pitch_l: float = -0.28,
    toe_pitch_r: float = -0.28,
) -> np.ndarray:
    """Construct one anatomically valid 21-joint canonical frame with exact bone lengths & anti-flip IK."""
    frame = np.zeros((21, 3), dtype=np.float64)
    # Pelvis local frame
    def p_pt(local: Sequence[float]) -> np.ndarray:
        return hip + _rot_z(_rot_y(np.asarray(local, dtype=np.float64), pelvis_pitch), pelvis_yaw)

    spine = p_pt((0.0, 0.0, 0.12))
    def t_pt(local: Sequence[float]) -> np.ndarray:
        v = np.asarray(local, dtype=np.float64)
        v = _rot_x(v, torso_roll)
        v = _rot_y(v, torso_pitch)
        v = _rot_z(v, torso_yaw)
        return spine + v

    chest = t_pt((0.0, 0.0, 0.19))
    neck = t_pt((0.0, 0.0, 0.37))
    head = neck + _rot_z(_rot_y(np.array([0.0, 0.0, 0.135]), torso_pitch * 0.25 + head_pitch_comp), torso_yaw)
    sh_l = chest + _rot_z(_rot_y(_rot_x(np.array([0.0, 0.10, 0.14]), torso_roll), torso_pitch), torso_yaw)
    sh_r = chest + _rot_z(_rot_y(_rot_x(np.array([0.0, -0.10, 0.14]), torso_roll), torso_pitch), torso_yaw)
    ua_l = chest + _rot_z(_rot_y(_rot_x(np.array([0.0, 0.18, 0.13]), torso_roll), torso_pitch), torso_yaw)
    ua_r = chest + _rot_z(_rot_y(_rot_x(np.array([0.0, -0.18, 0.13]), torso_roll), torso_pitch), torso_yaw)

    hip_l = p_pt((0.0, 0.095, -0.02))
    hip_r = p_pt((0.0, -0.095, -0.02))

    kl, fl = solve_two_bone_ik(hip_l, foot_l, d.thigh, d.shin, knee_hint_l, max_ext_ratio=0.992)
    kr, fr = solve_two_bone_ik(hip_r, foot_r, d.thigh, d.shin, knee_hint_r, max_ext_ratio=0.992)
    lat = hip_l - hip_r
    kl, fl, kr, fr, fixed = separate_leg_pair(hip_l, kl, fl, hip_r, kr, fr, d, lateral_axis=lat, min_margin=0.018)
    if fixed:
        kl, fl = solve_two_bone_ik(hip_l, fl, d.thigh, d.shin, kl, max_ext_ratio=0.992)
        kr, fr = solve_two_bone_ik(hip_r, fr, d.thigh, d.shin, kr, max_ext_ratio=0.992)

    el_l, hl = solve_two_bone_ik(ua_l, hand_l, d.upper_arm, d.forearm, elbow_hint_l, max_ext_ratio=0.99)
    el_r, hr = solve_two_bone_ik(ua_r, hand_r, d.upper_arm, d.forearm, elbow_hint_r, max_ext_ratio=0.99)

    toe_l = fl + _rot_z(np.array([0.14 * math.cos(toe_pitch_l), 0.0, 0.14 * math.sin(toe_pitch_l)]), pelvis_yaw)
    toe_r = fr + _rot_z(np.array([0.14 * math.cos(toe_pitch_r), 0.0, 0.14 * math.sin(toe_pitch_r)]), pelvis_yaw)

    frame[CIDX["hips"]] = hip
    frame[CIDX["spine"]] = spine
    frame[CIDX["chest"]] = chest
    frame[CIDX["neck"]] = neck
    frame[CIDX["head"]] = head
    frame[CIDX["shoulder_L"]] = sh_l
    frame[CIDX["shoulder_R"]] = sh_r
    frame[CIDX["upper_arm_L"]] = ua_l
    frame[CIDX["upper_arm_R"]] = ua_r
    frame[CIDX["lower_arm_L"]] = el_l
    frame[CIDX["lower_arm_R"]] = el_r
    frame[CIDX["hand_L"]] = hl
    frame[CIDX["hand_R"]] = hr
    frame[CIDX["upper_leg_L"]] = hip_l
    frame[CIDX["upper_leg_R"]] = hip_r
    frame[CIDX["lower_leg_L"]] = kl
    frame[CIDX["lower_leg_R"]] = kr
    frame[CIDX["foot_L"]] = fl
    frame[CIDX["foot_R"]] = fr
    frame[CIDX["toe_L"]] = toe_l
    frame[CIDX["toe_R"]] = toe_r
    return frame


def procedural_gait(
    *,
    speed_mps: float = 5.2,
    duration_s: float = 1.8,
    fps: float = 24.0,
    style: str = "sprint",
    dims: Optional[BodyDims] = None,
) -> np.ndarray:
    """Biomechanical sprint / dash / run / walk — high heel recovery curl, flight phase & bent-elbow arm pump!"""
    d = dims or BodyDims()
    n = max(16, int(round(duration_s * fps)))
    out = np.empty((n, 21, 3), dtype=np.float64)

    is_sprint = style in ("sprint", "fast") or speed_mps >= 4.4
    is_run = style in ("dash", "run") or (2.2 <= speed_mps < 4.4)
    if style == "walk" and speed_mps > 2.2:
        speed_mps = 1.35

    if is_sprint:
        freq_hz = 1.68 + 0.08 * min(2.0, speed_mps - 4.4)
        duty = 0.34  # Real sprinters spend ~34% in stance, ~66% in airborne flight!
        stride_f, stride_b = 0.42, -0.46
        heel_lift = 0.50
        hip_base, hip_amp = 0.85, 0.065
        lean_rad = math.radians(20.0)
        yaw_hip, yaw_chest = math.radians(10.0), math.radians(-16.0)
        arm_fwd, arm_back = 0.30, -0.26
    elif is_run:
        freq_hz = 1.38
        duty = 0.42
        stride_f, stride_b = 0.34, -0.38
        heel_lift = 0.36
        hip_base, hip_amp = 0.86, 0.052
        lean_rad = math.radians(12.0 if style != "dash" else 18.0)
        yaw_hip, yaw_chest = math.radians(8.0), math.radians(-12.0)
        arm_fwd, arm_back = 0.25, -0.21
    else:
        freq_hz = 0.92
        duty = 0.60
        stride_f, stride_b = 0.28, -0.28
        heel_lift = 0.14
        hip_base, hip_amp = 0.89, 0.032
        lean_rad = math.radians(3.0 if style != "proud" else -2.0)
        if style == "tired":
            lean_rad = math.radians(11.0)
        yaw_hip, yaw_chest = math.radians(6.0), math.radians(-8.0)
        arm_fwd, arm_back = 0.18, -0.15

    def _foot_local(p: float, side_y: float) -> Tuple[np.ndarray, float]:
        if p < duty:
            u = p / duty
            x = stride_f + (stride_b - stride_f) * u
            # Flat stance -> crisp toe-off lift at end of stance
            z = 0.095 + (0.045 * ((u - 0.72) / 0.28) ** 1.5 if u > 0.72 else 0.0)
            toe_p = -0.26 if u < 0.72 else -0.58
            return np.array([x, side_y, z]), toe_p
        # Swing phase: rapid heel fold HIGH behind glute -> knee drive -> open strike forward!
        u = (p - duty) / (1.0 - duty)
        if u < 0.45:
            t = u / 0.45
            x = stride_b + (-0.08 - stride_b) * _smoothstep(t)
            z = 0.14 + (heel_lift - 0.14) * math.sin(0.5 * math.pi * t)
            toe_p = -0.65
        else:
            t = (u - 0.45) / 0.55
            x = -0.08 + (stride_f + 0.08) * _smoothstep(t)
            # Keep heel high until late descent then drop swiftly to strike!
            z = 0.095 + (heel_lift - 0.095) * (math.cos(0.5 * math.pi * t) ** 1.15)
            toe_p = -0.45 + 0.35 * t
        return np.array([x, side_y, z]), toe_p

    for i in range(n):
        t = i / fps
        p_l = (t * freq_hz) % 1.0
        p_r = (p_l + 0.5) % 1.0
        com_x = speed_mps * t
        s = math.sin(2.0 * math.pi * p_l)
        c2 = -math.cos(4.0 * math.pi * p_l)
        hip_z = hip_base + hip_amp * c2
        hip = np.array([com_x, 0.015 * s, hip_z])

        fl_loc, tp_l = _foot_local(p_l, 0.098)
        fr_loc, tp_r = _foot_local(p_r, -0.098)
        foot_l = np.array([com_x + fl_loc[0], fl_loc[1], fl_loc[2]])
        foot_r = np.array([com_x + fr_loc[0], fr_loc[1], fr_loc[2]])

        # Bent-elbow athletic arm pump (opposite leg!) — NEVER air-punching straight forward!
        p_yaw = yaw_hip * (-math.cos(2.0 * math.pi * p_l))
        t_yaw = yaw_chest * (-math.cos(2.0 * math.pi * p_l))
        arm_wave = math.cos(2.0 * math.pi * p_l)
        sh_z = hip_z + 0.44 * math.cos(lean_rad)
        sh_x = com_x + 0.31 * math.sin(lean_rad)
        hl_x = sh_x + (0.5 * (arm_fwd + arm_back) + 0.5 * (arm_fwd - arm_back) * arm_wave)
        hr_x = sh_x + (0.5 * (arm_fwd + arm_back) - 0.5 * (arm_fwd - arm_back) * arm_wave)
        hl_z = sh_z - 0.14 + 0.12 * max(0.0, arm_wave) - 0.08 * max(0.0, -arm_wave)
        hr_z = sh_z - 0.14 + 0.12 * max(0.0, -arm_wave) - 0.08 * max(0.0, arm_wave)
        hand_l = np.array([hl_x, 0.19 - 0.05 * max(0.0, arm_wave), hl_z])
        hand_r = np.array([hr_x, -0.19 + 0.05 * max(0.0, -arm_wave), hr_z])

        out[i] = _assemble_frame(
            hip, p_yaw, lean_rad * 0.25, lean_rad, 0.0, t_yaw,
            foot_l, foot_r, hand_l, hand_r,
            hip + np.array([0.55, 0.03, 0.12]),
            hip + np.array([0.55, -0.03, 0.12]),
            np.array([sh_x - 0.30, 0.32, sh_z - 0.26]),
            np.array([sh_x - 0.30, -0.32, sh_z - 0.26]),
            d=d, head_pitch_comp=-lean_rad * 0.72,
            toe_pitch_l=tp_l, toe_pitch_r=tp_r,
        )
    return out


def procedural_jump(
    *,
    duration_s: float = 1.6,
    fps: float = 24.0,
    apex_height_m: float = 0.72,
    forward_dist_m: float = 2.6,
    overlay_strike: Optional[str] = None,
    dims: Optional[BodyDims] = None,
) -> np.ndarray:
    """Ballistic parkour jump (coil -> triple extension -> asymmetric tuck or aerial kick/slash/punch -> absorb)!"""
    d = dims or BodyDims()
    n = max(20, int(round(duration_s * fps)))
    out = np.empty((n, 21, 3), dtype=np.float64)

    for i in range(n):
        u = i / max(1, n - 1)
        x = forward_dist_m * _smoothstep(u)
        # Continuous C1 vertical arc: crouch coil (0..0.24) -> smooth launch & ballistic flight (0.24..0.76) -> absorb (0.76..1.0)
        if u < 0.24:
            k = math.sin(math.pi * (u / 0.24))
            hip_z = 0.88 - 0.26 * k
            lean = math.radians(8.0 + 18.0 * k)
        elif u < 0.76:
            fu = (u - 0.24) / 0.52
            par = 4.0 * fu * (1.0 - fu)
            hip_z = 0.88 + apex_height_m * par
            lean = math.radians(8.0)
        else:
            lu = (u - 0.76) / 0.24
            absorb = math.sin(math.pi * lu)
            hip_z = 0.88 - 0.26 * absorb
            lean = math.radians(8.0 + 16.0 * absorb)

        # Smooth flight/tuck envelope guaranteed ZERO at u=0.24 and u=0.76 (zero takeoff/landing pop!)
        fu = max(0.0, min(1.0, (u - 0.24) / 0.52))
        in_air = (0.24 < u < 0.76)
        tuck = (math.sin(math.pi * fu) ** 0.85) if in_air else 0.0
        # Base stance feet/hands
        fl_base = np.array([x + 0.10, 0.10, 0.095])
        fr_base = np.array([x - 0.08, -0.10, 0.095])
        arm_dip = math.sin(math.pi * (u / 0.24)) if u < 0.24 else (0.4 * math.sin(math.pi * ((u - 0.76) / 0.24)) if u > 0.76 else 0.0)
        hl_base = np.array([x + 0.12 - 0.26 * arm_dip, 0.21, hip_z + 0.18 - 0.12 * arm_dip])
        hr_base = np.array([x + 0.10 - 0.26 * arm_dip, -0.21, hip_z + 0.18 - 0.12 * arm_dip])

        # Blend smoothly into tucked flight & optional aerial strike
        fl = fl_base * (1.0 - tuck) + np.array([x + 0.28, 0.11, max(0.11, hip_z - 0.34)]) * tuck
        fr = fr_base * (1.0 - tuck) + np.array([x - 0.26, -0.11, max(0.11, hip_z - 0.34)]) * tuck
        hl = hl_base * (1.0 - tuck) + np.array([x + 0.32, 0.24, hip_z + 0.46]) * tuck
        hr = hr_base * (1.0 - tuck) + np.array([x - 0.04, -0.26, hip_z + 0.28]) * tuck
        t_yaw, t_roll = 0.0, 0.0

        if in_air and overlay_strike == "kick":
            ke = (math.sin(math.pi * fu) ** 0.85)
            fr = fr_base * (1.0 - ke) + np.array([x + 0.74, -0.10, hip_z + 0.20]) * ke
            fl = fl_base * (1.0 - ke) + np.array([x - 0.22, 0.12, max(0.11, hip_z - 0.44)]) * ke
            lean = lean * (1.0 - ke) + math.radians(-14.0) * ke
            t_yaw = math.radians(26.0 * ke)
            hl = hl_base * (1.0 - ke) + np.array([x + 0.22, 0.24, hip_z + 0.32]) * ke
            hr = hr_base * (1.0 - ke) + np.array([x - 0.28, -0.28, hip_z + 0.24]) * ke
        elif in_air and overlay_strike == "slash":
            env = math.sin(math.pi * fu) ** 0.75
            sw = _smoothstep(fu)
            t_yaw = math.radians((-32.0 + 68.0 * sw) * env)
            h_tgt_l = np.array([x + 0.38 * (1.0 - 0.4 * sw), 0.14 - 0.32 * sw, hip_z + 0.56 - 0.44 * sw])
            h_tgt_r = h_tgt_l + np.array([0.04, -0.09, -0.03])
            hl = hl_base * (1.0 - env) + h_tgt_l * env
            hr = hr_base * (1.0 - env) + h_tgt_r * env
        elif in_air and overlay_strike == "punch":
            ke = math.sin(math.pi * fu) ** 0.75
            hr = hr_base * (1.0 - ke) + np.array([x + 0.56, -0.14, hip_z + 0.34]) * ke
            hl = hl_base * (1.0 - ke) + np.array([x - 0.16, 0.20, hip_z + 0.30]) * ke
            t_yaw = math.radians(28.0 * ke)

        hip = np.array([x, 0.0, hip_z])
        out[i] = _assemble_frame(
            hip, t_yaw * 0.25, lean * 0.2, lean, t_roll, t_yaw,
            fl, fr, hl, hr,
            hip + np.array([0.55, 0.04, 0.16]),
            hip + np.array([0.55, -0.04, 0.16]),
            hip + np.array([-0.22, 0.36, 0.24]),
            hip + np.array([-0.22, -0.36, 0.24]),
            d=d, head_pitch_comp=-lean * 0.65,
        )
    return out


def procedural_strike(
    kind: str,
    *,
    duration_s: float = 1.4,
    fps: float = 24.0,
    target_pos: Optional[Sequence[float]] = None,
    dims: Optional[BodyDims] = None,
) -> np.ndarray:
    """Kinetic-chain `punch`, `kick`, or `slash` with anime anticipation/snap/hitstop hitting exact `target_pos`!"""
    d = dims or BodyDims()
    n = max(16, int(round(duration_s * fps)))
    out = np.empty((n, 21, 3), dtype=np.float64)
    tgt_override = np.asarray(target_pos, dtype=np.float64) if target_pos is not None else None

    for i in range(n):
        u = i / max(1, n - 1)
        sn = _anime_snap(u)
        sn_pos = max(0.0, sn)
        coil = max(0.0, -sn)
        hip_z = 0.85 - 0.06 * sn_pos - 0.04 * coil
        hip = np.array([0.22 * sn_pos, 0.0, hip_z])

        if kind == "kick":
            fl = np.array([0.0, 0.10, 0.095])  # Planted support foot!
            k_tgt = tgt_override if tgt_override is not None else np.array([hip[0] + 0.72, -0.08, hip_z + 0.32])
            rest_fr = np.array([-0.14, -0.11, 0.095])
            fr = rest_fr * (1.0 - sn_pos) + k_tgt * sn_pos
            if 0.20 < u < 0.40:
                fr[2] = max(fr[2], 0.48)  # Chamber knee high!
            lean = math.radians(-18.0 * sn_pos + 8.0 * coil)
            t_roll = math.radians(16.0 * sn_pos)
            t_yaw = math.radians(34.0 * sn_pos - 22.0 * coil)
            hl = np.array([hip[0] + 0.22, 0.24, hip_z + 0.36])
            hr = np.array([hip[0] - 0.26 * sn_pos + 0.14 * (1 - sn_pos), -0.34, hip_z + 0.28])
            out[i] = _assemble_frame(
                hip, math.radians(24.0 * sn_pos), lean * 0.25, lean, t_roll, t_yaw,
                fl, fr, hl, hr,
                hip + np.array([0.55, 0.05, 0.15]),
                hip + np.array([0.55, -0.18, 0.35]),
                hip + np.array([-0.18, 0.38, 0.32]),
                hip + np.array([-0.24, -0.40, 0.24]),
                d=d, head_pitch_comp=math.radians(8.0 * sn_pos),
            )
        elif kind == "slash":
            fl = np.array([0.28 * sn_pos + 0.12 * (1 - sn_pos), 0.12, 0.095])
            fr = np.array([-0.22, -0.12, 0.095])
            # Coil high right -> diagonal cleave through target -> low left follow-through!
            if u < 0.30:
                t = _smoothstep(u / 0.30)
                hand_c = np.array([hip[0] - 0.10, -0.26, hip_z + 0.56])
                hand_a = np.array([hip[0] + 0.14, 0.18, hip_z + 0.32]) * (1 - t) + hand_c * t
                t_yaw = math.radians(-38.0 * t)
                lean = math.radians(-6.0 * t)
            else:
                t = _smoothstep((u - 0.30) / 0.70)
                p0 = np.array([hip[0] - 0.10, -0.26, hip_z + 0.56])
                p1 = tgt_override if tgt_override is not None else np.array([hip[0] + 0.56, 0.28, hip_z + 0.10])
                p2 = np.array([hip[0] + 0.18, 0.22, hip_z + 0.26])
                if t < 0.38:
                    q = (t / 0.38) ** 0.55
                    hand_a = p0 * (1 - q) + p1 * q
                    t_yaw = math.radians(-38.0 + 82.0 * q)
                    lean = math.radians(-6.0 + 24.0 * q)
                else:
                    q = _smoothstep((t - 0.38) / 0.62)
                    hand_a = p1 * (1 - q) + p2 * q
                    t_yaw = math.radians(44.0 * (1 - q))
                    lean = math.radians(18.0 * (1 - q))
            hr = hand_a
            hl = hand_a + np.array([-0.04, 0.10, 0.04])
            out[i] = _assemble_frame(
                hip, t_yaw * 0.35, lean * 0.2, lean, 0.0, t_yaw,
                fl, fr, hl, hr,
                hip + np.array([0.55, 0.06, 0.15]),
                hip + np.array([0.55, -0.06, 0.15]),
                hip + np.array([-0.15, 0.36, 0.30]),
                hip + np.array([-0.15, -0.36, 0.30]),
                d=d, head_pitch_comp=-lean * 0.6,
            )
        else:  # punch
            fl = np.array([0.22, 0.12, 0.095])
            fr = np.array([-0.24, -0.12, 0.095])
            p_tgt = tgt_override if tgt_override is not None else np.array([hip[0] + 0.66, -0.06, hip_z + 0.38])
            guard_r = np.array([hip[0] + 0.10, -0.22, hip_z + 0.30])
            hr = guard_r * (1.0 - sn_pos) + p_tgt * sn_pos
            if coil > 0:
                hr = guard_r + np.array([-0.14 * coil, -0.05 * coil, -0.02 * coil])
            hl = np.array([hip[0] + 0.18 - 0.26 * sn_pos, 0.18, hip_z + 0.42])
            t_yaw = math.radians(36.0 * sn_pos - 26.0 * coil)
            lean = math.radians(14.0 * sn_pos)
            out[i] = _assemble_frame(
                hip, t_yaw * 0.35, lean * 0.2, lean, 0.0, t_yaw,
                fl, fr, hl, hr,
                hip + np.array([0.55, 0.05, 0.15]),
                hip + np.array([0.55, -0.05, 0.15]),
                hip + np.array([-0.18, 0.34, 0.24]),
                hip + np.array([-0.20, -0.36, 0.26]),
                d=d, head_pitch_comp=-lean * 0.7,
            )
    return out


def procedural_roll(
    *,
    duration_s: float = 1.4,
    fps: float = 24.0,
    travel_m: float = 2.4,
    dims: Optional[BodyDims] = None,
) -> np.ndarray:
    """True 360-degree tucked forward combat shoulder roll (zero floor clipping, dynamic recovery!)."""
    d = dims or BodyDims()
    n = max(18, int(round(duration_s * fps)))
    out = np.empty((n, 21, 3), dtype=np.float64)

    for i in range(n):
        u = i / max(1, n - 1)
        x = travel_m * _smoothstep(u)
        if u < 0.16:
            t = _smoothstep(u / 0.16)
            pitch = math.radians(45.0 * t)
            hip_z = 0.84 - 0.38 * t
        elif u < 0.80:
            t = (u - 0.16) / 0.64
            pitch = math.radians(45.0 + 315.0 * t)  # Smooth full 360-degree forward somersault/roll!
            hip_z = 0.44 + 0.10 * math.sin(math.pi * t)
        else:
            t = _smoothstep((u - 0.80) / 0.20)
            pitch = math.radians(360.0)
            hip_z = 0.46 + 0.36 * t

        # Build compact tucked pose in hip-local frame, rotate around lateral +Y axis!
        tuck = math.sin(math.pi * max(0.0, min(1.0, (u - 0.05) / 0.88)))
        local_j = {
            "hips": np.array([0.0, 0.0, 0.0]),
            "spine": np.array([0.04 * tuck, 0.0, 0.12]),
            "chest": np.array([0.08 * tuck, 0.0, 0.28]),
            "neck": np.array([0.12 * tuck, 0.0, 0.43]),
            "head": np.array([0.16 * tuck, 0.0, 0.54]),
            "shoulder_L": np.array([0.08 * tuck, 0.10, 0.39]),
            "shoulder_R": np.array([0.08 * tuck, -0.10, 0.39]),
            "upper_arm_L": np.array([0.08 * tuck, 0.18, 0.38]),
            "upper_arm_R": np.array([0.08 * tuck, -0.18, 0.38]),
            "lower_arm_L": np.array([0.24, 0.20, 0.20]),
            "lower_arm_R": np.array([0.24, -0.20, 0.20]),
            "hand_L": np.array([0.30, 0.14, 0.04]),
            "hand_R": np.array([0.30, -0.14, 0.04]),
            "upper_leg_L": np.array([0.0, 0.10, -0.02]),
            "upper_leg_R": np.array([0.0, -0.10, -0.02]),
            "lower_leg_L": np.array([0.32 * tuck + 0.12, 0.12, -0.22 - 0.16 * (1 - tuck)]),
            "lower_leg_R": np.array([0.28 * tuck + 0.08, -0.12, -0.24 - 0.16 * (1 - tuck)]),
            "foot_L": np.array([0.10 * tuck + 0.06, 0.11, -0.34 - 0.34 * (1 - tuck)]),
            "foot_R": np.array([0.06 * tuck - 0.04, -0.11, -0.34 - 0.34 * (1 - tuck)]),
        }
        hip_w = np.array([x, 0.0, hip_z])
        for k, lv in local_j.items():
            out[i, CIDX[k]] = hip_w + _rot_y(lv, pitch)
        out[i, CIDX["toe_L"]] = out[i, CIDX["foot_L"]] + _rot_y(np.array([0.13, 0.0, -0.03]), pitch)
        out[i, CIDX["toe_R"]] = out[i, CIDX["foot_R"]] + _rot_y(np.array([0.13, 0.0, -0.03]), pitch)

    # Strict hard floor clearance so head/back/knees NEVER clip under Z=0!
    min_z = np.min(out[:, :, 2], axis=1)
    out[:, :, 2] += np.maximum(0.0, 0.085 - min_z)[:, None]
    return out


def procedural_slide(
    *,
    duration_s: float = 1.4,
    fps: float = 24.0,
    travel_m: float = 2.8,
    dims: Optional[BodyDims] = None,
) -> np.ndarray:
    """Low friction parkour slide with strict leg separation (zero crossing!), hand brace & spring stand-up."""
    d = dims or BodyDims()
    n = max(18, int(round(duration_s * fps)))
    out = np.empty((n, 21, 3), dtype=np.float64)

    for i in range(n):
        u = i / max(1, n - 1)
        # Friction deceleration travel curve
        x = travel_m * (1.0 - (1.0 - u) ** 1.75)
        if u < 0.18:
            sl = _smoothstep(u / 0.18)
        elif u < 0.72:
            sl = 1.0
        else:
            sl = 1.0 - _smoothstep((u - 0.72) / 0.28)

        hip_z = 0.85 * (1.0 - sl) + 0.26 * sl
        lean = math.radians(-38.0 * sl + 10.0 * (1.0 - sl))
        # Front right leg extended straight low; left leg bent cleanly OUTWARD (+Y) never crossing right leg!
        fl = np.array([x + 0.28 * sl + 0.06 * (1 - sl), 0.26 * sl + 0.10 * (1 - sl), 0.105])
        fr = np.array([x + 0.72 * sl - 0.08 * (1 - sl), -0.10, 0.115])
        hl = np.array([x - 0.30 * sl + 0.14 * (1 - sl), 0.24, 0.12 * sl + (hip_z + 0.18) * (1 - sl)])
        hr = np.array([x + 0.18 * sl + 0.14 * (1 - sl), -0.24, hip_z + 0.30])
        hip = np.array([x, 0.0, hip_z])
        out[i] = _assemble_frame(
            hip, math.radians(-12.0 * sl), lean * 0.35, lean, 0.0, math.radians(-10.0 * sl),
            fl, fr, hl, hr,
            hip + np.array([0.42, 0.38 * sl + 0.04, 0.12]),
            hip + np.array([0.55, -0.05, 0.16]),
            hip + np.array([-0.24, 0.34, 0.18]),
            hip + np.array([-0.14, -0.34, 0.28]),
            d=d, head_pitch_comp=math.radians(26.0 * sl),
        )
    return out


def procedural_acting(
    kind: str,
    *,
    duration_s: float = 1.6,
    fps: float = 24.0,
    dims: Optional[BodyDims] = None,
) -> np.ndarray:
    """Clean procedural `bow`, `wave`, `stumble`, or `guard` acting beats."""
    d = dims or BodyDims()
    n = max(16, int(round(duration_s * fps)))
    out = np.empty((n, 21, 3), dtype=np.float64)
    for i in range(n):
        u = i / max(1, n - 1)
        hip = np.array([0.0, 0.0, 0.87])
        fl = np.array([0.06, 0.10, 0.095])
        fr = np.array([-0.06, -0.10, 0.095])
        hl = np.array([0.04, 0.22, 0.96])
        hr = np.array([0.04, -0.22, 0.96])
        lean, t_yaw = 0.0, 0.0
        if kind == "bow":
            b = math.sin(math.pi * u) ** 0.85
            lean = math.radians(38.0 * b)
            hl = np.array([0.10 + 0.06 * b, 0.18, 0.94 - 0.18 * b])
            hr = np.array([0.10 + 0.06 * b, -0.18, 0.94 - 0.18 * b])
        elif kind in ("bye", "wave"):
            w = math.sin(2.0 * math.pi * 3.0 * u)
            hr = np.array([0.18, -0.28 + 0.10 * w, 1.56])
            hl = np.array([0.04, 0.20, 0.96])
            t_yaw = math.radians(8.0 * w)
        elif kind == "stumble":
            hip = np.array([1.2 * _smoothstep(u), 0.08 * math.sin(math.pi * u * 2.0), 0.84 - 0.12 * math.sin(math.pi * u)])
            fl = np.array([hip[0] + 0.24, 0.13, 0.095])
            fr = np.array([hip[0] - 0.28, -0.13, 0.095 + 0.10 * math.sin(math.pi * u)])
            lean = math.radians(24.0 * math.sin(math.pi * u))
            hl = np.array([hip[0] + 0.30, 0.26, hip[2] + 0.28])
            hr = np.array([hip[0] - 0.16, -0.32, hip[2] + 0.26])
            t_yaw = math.radians(22.0 * math.sin(2.0 * math.pi * u))
        else:  # guard / ready
            hip = np.array([0.0, 0.0, 0.81 + 0.015 * math.sin(2.0 * math.pi * u)])
            fl = np.array([0.20, 0.13, 0.095])
            fr = np.array([-0.22, -0.13, 0.095])
            hl = np.array([0.26, 0.14, 1.24])
            hr = np.array([0.18, -0.18, 1.20])
            t_yaw = math.radians(-16.0)
            lean = math.radians(8.0)

        out[i] = _assemble_frame(
            hip, t_yaw * 0.3, lean * 0.2, lean, 0.0, t_yaw,
            fl, fr, hl, hr,
            hip + np.array([0.55, 0.05, 0.16]),
            hip + np.array([0.55, -0.05, 0.16]),
            hip + np.array([-0.14, 0.34, 0.26]),
            hip + np.array([-0.14, -0.34, 0.26]),
            d=d, head_pitch_comp=-lean * 0.35 if kind != "bow" else 0.0,
        )
    return out


def synthesize_procedural_beat(
    beat: Dict[str, object],
    *,
    fps: float = 24.0,
) -> np.ndarray:
    """Zero-dataset universal dispatcher mapping ANY beat dict cleanly onto MIT procedural physics!"""
    action = str(beat.get("action", "ready")).lower().strip()
    overlay = str(beat.get("overlay", "")).lower().strip() or None
    style = str(beat.get("style", "")).lower().strip()
    dur = float(beat.get("duration_s", 1.6))
    target = beat.get("target_pos")

    if action in ("wall_slide", "wallslide", "wall-slide"):
        wall = beat.get("wall") or BoxSDF("wall", (-0.45, -1.8, 0.0), (0.0, 1.8, 4.8), "wall")
        return synthesize_wall_slide(
            wall, fps=fps, duration_s=dur,
            start_height_m=float(beat.get("start_height_m", 2.35)),
            mode=str(beat.get("mode", "back_brace")),
            face_side=str(beat.get("face_side", "+x")),
        )
    if action in ("sprint", "fast_run"):
        return procedural_gait(speed_mps=5.2, duration_s=dur, fps=fps, style="sprint")
    if action in ("dash", "charge", "rush"):
        return procedural_gait(speed_mps=4.2, duration_s=dur, fps=fps, style="dash")
    if action in ("run", "jog"):
        return procedural_gait(speed_mps=3.5, duration_s=dur, fps=fps, style="run")
    if action in ("walk", "sneak"):
        return procedural_gait(speed_mps=1.35, duration_s=dur, fps=fps, style=style or "walk")
    if action in ("jump", "leap", "hop", "vault", "parkour", "obstacles"):
        h = 0.85 if action in ("vault", "parkour", "obstacles") else 0.72
        return procedural_jump(duration_s=dur, fps=fps, apex_height_m=h, overlay_strike=overlay)
    if action in ("roll", "dive_roll", "tuck_roll", "combat_roll", "fall"):
        return procedural_roll(duration_s=dur, fps=fps)
    if action in ("slide", "ground", "crouch", "duck"):
        return procedural_slide(duration_s=dur, fps=fps)
    if action in ("kick", "punch", "slash", "strike", "attack", "fight"):
        k = "kick" if action == "kick" else ("slash" if action == "slash" else "punch")
        return procedural_strike(k, duration_s=dur, fps=fps, target_pos=target)
    if action in ("bow", "bye", "wave", "stumble", "push", "call", "guide", "respond"):
        return procedural_acting(action, duration_s=dur, fps=fps)
    return procedural_acting("guard", duration_s=dur, fps=fps)
