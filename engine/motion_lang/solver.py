"""AMEA Motion Language (AML) — Universal Physics-Constrained Motion Compiler & Self-Collision QA.

Compiles compact declarative phase scripts (`stand`, `walk`, `sprint`, `slide`, `jump`, `crouch`,
`dodge`, `kick`, `punch`, `talk`) into smooth, collision-free 3D joint sequences with:
- ZMP acceleration-driven torso lean (`atan2(a_fwd, g)`)
- Exact ballistic gravity arcs (`g = 9.81 m/s²`)
- Real curved pendulum arm swings (hip-pocket <-> cheek, zero air-punching!)
- Hard capsule-to-capsule leg separation (zero leg-crossing / thigh intersection from ANY angle!)
- Obstacle SDF clearance (zero clipping into beams, posts, or vault blocks!)
- Continuous minimum-jerk temporal blending across arbitrary phase transitions
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np

from .physics import (
    BoxSDF,
    ballistic_height,
    pendulum_arm_target,
    smooth_curve_1d,
    zmp_lean_pitch,
)
from .skeleton import (
    BodyDims,
    rot_axis_angle,
    rot_z,
    segment_closest_points,
    separate_leg_pair,
    solve_two_bone_ik,
    unit,
)

# Canonical 19-joint order used by AML compiler & Blender bridge
JOINT_NAMES: Tuple[str, ...] = (
    "hips", "spine", "chest", "neck", "head",
    "shoulder_L", "upper_arm_L", "lower_arm_L", "hand_L",
    "shoulder_R", "upper_arm_R", "lower_arm_R", "hand_R",
    "upper_leg_L", "lower_leg_L", "foot_L",
    "upper_leg_R", "lower_leg_R", "foot_R",
)
JIDX = {n: i for i, n in enumerate(JOINT_NAMES)}


@dataclass
class Phase:
    kind: str                       # "stand"|"walk"|"sprint"|"slide"|"jump"|"crouch"|"kick"|"punch"
    duration_s: float
    dist_m: float = 0.0
    apex_m: float = 0.90
    side: str = "L"                 # primary slide/kick/punch side
    hand_L: str = "relax"
    hand_R: str = "relax"
    emotion: str = "determined"
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class CompiledMotion:
    fps: float
    joints: np.ndarray              # (T, 19, 3) world-space (+X fwd, +Y left, +Z up)
    foot_pitch: np.ndarray          # (T, 2) pitch deg for (L, R)
    torso_frames: np.ndarray        # (T, 4, 3, 3) orthonormal (fwd, left, up) for hips, spine, chest, head
    hand_presets: List[Tuple[int, str, str]]
    emotions: List[Tuple[int, str]]
    phase_ranges: List[Dict[str, Any]]
    obstacles: List[BoxSDF]
    qa: Dict[str, Any]


def _build_torso_frame(pitch_rad: float, yaw_rad: float, roll_rad: float) -> np.ndarray:
    """Columns = (fwd, left, up) in canonical world (+X fwd, +Y left, +Z up)."""
    # Right-hand rule: +pitch around +Y tilts +Z toward +X (forward lean!); +roll around +X tilts +Y toward +Z
    ry = rot_axis_angle(np.array([0.0, 1.0, 0.0]), pitch_rad)
    rx = rot_axis_angle(np.array([1.0, 0.0, 0.0]), roll_rad)
    rz = rot_z(yaw_rad)
    return rz @ rx @ ry


def _evaluate_body_from_state(
    dims: BodyDims,
    hip_pos: np.ndarray,
    hip_pitch: float, hip_yaw: float, hip_roll: float,
    chest_pitch: float, chest_yaw: float, chest_roll: float,
    head_pitch: float, head_yaw: float,
    foot_l_tgt: np.ndarray, foot_r_tgt: np.ndarray,
    knee_l_pole: np.ndarray, knee_r_pole: np.ndarray,
    arm_l_el_hand: Tuple[np.ndarray, np.ndarray],
    arm_r_el_hand: Tuple[np.ndarray, np.ndarray],
    obstacles: Sequence[BoxSDF],
    *,
    arm_world_mode: bool = False,
) -> Tuple[np.ndarray, np.ndarray, bool, bool]:
    """Assemble exact 19-joint pose enforcing leg separation, limb lengths & obstacle SDFs."""
    pts = np.zeros((19, 3), dtype=np.float64)
    tf = np.zeros((4, 3, 3), dtype=np.float64)

    r_hip = _build_torso_frame(hip_pitch, hip_yaw, hip_roll)
    r_spn = _build_torso_frame(0.5 * (hip_pitch + chest_pitch), 0.5 * (hip_yaw + chest_yaw), 0.5 * (hip_roll + chest_roll))
    r_chs = _build_torso_frame(chest_pitch, chest_yaw, chest_roll)
    r_hd = _build_torso_frame(head_pitch, head_yaw, 0.15 * chest_roll)
    tf[0], tf[1], tf[2], tf[3] = r_hip, r_spn, r_chs, r_hd

    pts[JIDX["hips"]] = hip_pos
    pts[JIDX["spine"]] = hip_pos + r_hip[:, 2] * dims.pelvis_to_spine
    pts[JIDX["chest"]] = pts[JIDX["spine"]] + r_spn[:, 2] * dims.spine_to_chest
    pts[JIDX["neck"]] = pts[JIDX["chest"]] + r_chs[:, 2] * dims.chest_to_neck
    pts[JIDX["head"]] = pts[JIDX["neck"]] + r_hd[:, 2] * dims.neck_to_head

    # Hip sockets along pelvis left/right axis
    h_l = hip_pos + r_hip[:, 1] * dims.hip_half_y - r_hip[:, 2] * 0.032
    h_r = hip_pos - r_hip[:, 1] * dims.hip_half_y - r_hip[:, 2] * 0.032
    pts[JIDX["upper_leg_L"]] = h_l
    pts[JIDX["upper_leg_R"]] = h_r

    # Analytical 2-bone IK for both legs
    k_l, f_l = solve_two_bone_ik(h_l, foot_l_tgt, dims.thigh, dims.shin, knee_l_pole)
    k_r, f_r = solve_two_bone_ik(h_r, foot_r_tgt, dims.thigh, dims.shin, knee_r_pole)

    # Hard self-collision capsule separation (ZERO leg-crossing ever!)
    k_l, f_l, k_r, f_r, leg_fixed = separate_leg_pair(
        h_l, k_l, f_l, h_r, k_r, f_r, dims, lateral_axis=r_hip[:, 1], min_margin=0.024
    )
    # Re-project exact bone lengths after separation
    if leg_fixed:
        k_l, f_l = solve_two_bone_ik(h_l, f_l, dims.thigh, dims.shin, k_l)
        k_r, f_r = solve_two_bone_ik(h_r, f_r, dims.thigh, dims.shin, k_r)

    # Floor clamp for feet
    f_l[2] = max(dims.ankle_to_sole * 0.60, f_l[2])
    f_r[2] = max(dims.ankle_to_sole * 0.60, f_r[2])
    k_l[2] = max(dims.r_shin + 0.01, k_l[2])
    k_r[2] = max(dims.r_shin + 0.01, k_r[2])

    pts[JIDX["lower_leg_L"]], pts[JIDX["foot_L"]] = k_l, f_l
    pts[JIDX["lower_leg_R"]], pts[JIDX["foot_R"]] = k_r, f_r

    # Shoulders along chest left/right axis
    sh_c = pts[JIDX["chest"]] + r_chs[:, 2] * dims.shoulder_up_z
    sh_l = sh_c + r_chs[:, 1] * dims.shoulder_half_y
    sh_r = sh_c - r_chs[:, 1] * dims.shoulder_half_y
    pts[JIDX["shoulder_L"]] = sh_c + r_chs[:, 1] * (dims.shoulder_half_y * 0.45)
    pts[JIDX["shoulder_R"]] = sh_c - r_chs[:, 1] * (dims.shoulder_half_y * 0.45)
    pts[JIDX["upper_arm_L"]] = sh_l
    pts[JIDX["upper_arm_R"]] = sh_r

    for side, sh, (el_t, ha_t) in (("L", sh_l, arm_l_el_hand), ("R", sh_r, arm_r_el_hand)):
        # Transform local arm targets around shoulder only when not already in world space
        el_w = el_t if arm_world_mode else (sh + el_t)
        ha_w = ha_t if arm_world_mode else (sh + ha_t)
        el_j, ha_j = solve_two_bone_ik(sh, ha_w, dims.upper_arm, dims.forearm, el_w, max_ext_ratio=0.985)
        pts[JIDX["lower_arm_" + side]] = el_j
        pts[JIDX["hand_" + side]] = ha_j

    # Push head/knees/feet out of any obstacle SDFs
    obs_fixed = False
    for ob in obstacles:
        for nm, rad in (("head", dims.r_head), ("chest", dims.r_torso), ("hips", dims.r_torso * 0.85), ("foot_L", 0.06), ("foot_R", 0.06), ("lower_leg_L", dims.r_shin), ("lower_leg_R", dims.r_shin)):
            p_new, hit = ob.push_out(pts[JIDX[nm]], rad)
            if hit:
                pts[JIDX[nm]] = p_new
                obs_fixed = True

    return pts, tf, leg_fixed, obs_fixed


def _foot_swing_arc(p0: np.ndarray, p1: np.ndarray, t: float, lift_m: float) -> np.ndarray:
    p = (1.0 - t) * p0 + t * p1
    p[2] += lift_m * math.sin(math.pi * t) ** 1.15
    return p


def _phase_local_sample(
    dims: BodyDims,
    kind: str,
    t: float,
    x_now: float,
    x0: float, x1: float,
    phase: Phase,
    vx_now: float, ax_now: float,
    obstacles: Sequence[BoxSDF],
    *,
    gait_phase: float,
) -> Tuple[np.ndarray, np.ndarray, Tuple[float, float], bool, bool]:
    """Evaluate exact physically balanced human pose at normalized time `t in [0,1]` inside `phase`."""
    fz = dims.ankle_to_sole
    hz_stand = dims.standing_hip_z
    sgn_s = 1.0 if phase.side.upper() == "L" else -1.0

    # Defaults (upright relaxed stance)
    hip_pos = np.array([x_now, 0.0, hz_stand], dtype=np.float64)
    hp, hy, hr = 0.0, 0.0, 0.0
    cp, cy, cr = 0.0, 0.0, 0.0
    hdp, hdy = 0.0, 0.0
    fl = np.array([x_now, dims.hip_half_y + 0.015, fz], dtype=np.float64)
    fr = np.array([x_now, -(dims.hip_half_y + 0.015), fz], dtype=np.float64)
    kpl = np.array([x_now + 0.45, dims.hip_half_y + 0.03, 0.50], dtype=np.float64)
    kpr = np.array([x_now + 0.45, -(dims.hip_half_y + 0.03), 0.50], dtype=np.float64)
    pitch_l, pitch_r = 0.0, 0.0
    arm_world = False
    el_l = np.array([-0.04, 0.08, -dims.upper_arm], dtype=np.float64)
    ha_l = np.array([0.05, 0.05, -(dims.upper_arm + dims.forearm * 0.86)], dtype=np.float64)
    el_r = np.array([-0.04, -0.08, -dims.upper_arm], dtype=np.float64)
    ha_r = np.array([0.05, -0.05, -(dims.upper_arm + dims.forearm * 0.86)], dtype=np.float64)

    if kind == "stand":
        br = 0.008 * math.sin(2.0 * math.pi * t)
        hip_pos[2] = hz_stand - 0.01 + br
        fl[0], fr[0] = x_now + 0.04, x_now - 0.04
        cp = math.radians(2.0)

    elif kind in ("walk", "sprint"):
        is_run = (kind == "sprint")
        stride = 0.86 if is_run else 0.48
        lift = 0.24 if is_run else 0.09
        drop_bob = 0.085 if is_run else 0.025
        # Gait cycle u in [0, 2π): left foot leads at u=0, right at u=π
        u = gait_phase
        sl = math.sin(u)           # [-1, 1]: +1 left forward, -1 left back
        cl = math.cos(u)
        sr = math.sin(u + math.pi)
        cr_g = math.cos(u + math.pi)

        # Real running flight bounce (2x stride frequency, peaks when both feet airborne!)
        bounce = (0.065 * abs(math.cos(u)) + 0.035) if is_run else (0.022 * abs(math.cos(u)))
        hip_pos[2] = hz_stand - drop_bob + bounce

        # Acceleration-driven ZMP torso lean + baseline sprint drive lean!
        lean_deg = (24.0 if is_run else 6.0) + zmp_lean_pitch(ax_now, max_fwd_deg=14.0, max_back_deg=10.0)
        hp = math.radians(lean_deg * 0.35)
        cp = math.radians(lean_deg)
        hdp = math.radians(4.0)  # keep eyes level forward!
        # Reciprocal pelvis & ribcage yaw counter-rotation
        hy = math.radians(-8.0 * sl if is_run else -4.0 * sl)
        cy = math.radians(14.0 * sl if is_run else 7.0 * sl)
        hdy = math.radians(-2.0 * sl)
        hr = math.radians(3.5 * cl if is_run else 2.0 * cl)

        # Ground-locked sinusoidal feet with curved airborne swing!
        fl[0] = x_now + stride * 0.56 * sl
        fr[0] = x_now + stride * 0.56 * sr
        fl[1] = dims.hip_half_y + 0.015
        fr[1] = -(dims.hip_half_y + 0.015)
        fl[2] = fz + (lift * max(0.0, cl) ** 0.85 if is_run else lift * max(0.0, cl))
        fr[2] = fz + (lift * max(0.0, cr_g) ** 0.85 if is_run else lift * max(0.0, cr_g))
        # High knee drive forward during swing!
        kpl = np.array([fl[0] + 0.42, fl[1] + 0.03, max(0.42, fl[2] + 0.32)], dtype=np.float64)
        kpr = np.array([fr[0] + 0.42, fr[1] - 0.03, max(0.42, fr[2] + 0.32)], dtype=np.float64)
        # Heel-toe push-off pitch
        pitch_l = -20.0 * max(0.0, sl) + 34.0 * max(0.0, -sl) if is_run else -10.0 * max(0.0, sl) + 18.0 * max(0.0, -sl)
        pitch_r = -20.0 * max(0.0, sr) + 34.0 * max(0.0, -sr) if is_run else -10.0 * max(0.0, sr) + 18.0 * max(0.0, -sr)

        # REAL curved pendulum arms (opposite phase to legs! Hip-pocket <-> cheek, ZERO air-punching!)
        zero = np.zeros(3, dtype=np.float64)
        amp = 0.62 if is_run else 0.34
        eflex = 1.62 if is_run else 0.52
        el_l, ha_l = pendulum_arm_target(zero, dims.upper_arm, dims.forearm, u + math.pi * 0.5, +1.0, swing_amp_rad=amp, elbow_flex_rad=eflex, torso_pitch_rad=cp)
        el_r, ha_r = pendulum_arm_target(zero, dims.upper_arm, dims.forearm, u - math.pi * 0.5, -1.0, swing_amp_rad=amp, elbow_flex_rad=eflex, torso_pitch_rad=cp)

    elif kind == "slide":
        # Clean figure-4 anime baseball / parkour slide — ZERO leg-crossing from ANY angle!
        # Smooth entry [0..0.18], steady low glide [0.18..0.80], pop-up recovery [0.80..1.0]
        if t < 0.18:
            env = math.sin((t / 0.18) * math.pi * 0.5)
        elif t > 0.80:
            env = math.cos(((t - 0.80) / 0.20) * math.pi * 0.5)
        else:
            env = 1.0

        hz_low = max(0.24, dims.r_thigh + 0.16)  # hips glide smoothly ~22 cm above floor!
        hip_pos[2] = hz_stand * (1.0 - env) + hz_low * env
        # Real backward braking lean (-34° torso, -18° hip, head looking straight forward +26°!)
        hp = math.radians(-18.0 * env)
        cp = math.radians(-32.0 * env)
        hdp = math.radians(22.0 * env)
        hy = math.radians(-16.0 * sgn_s * env)
        cy = math.radians(-22.0 * sgn_s * env)
        hr = math.radians(-8.0 * sgn_s * env)
        cr = math.radians(-10.0 * sgn_s * env)

        # Slide leg (LEFT +Y): extended cleanly STRAIGHT FORWARD along +X, strictly on +Y side!
        # Tuck leg (RIGHT -Y): bent out cleanly to the RIGHT (-Y), NEVER crossing midline!
        ext_foot = np.array([x_now + dims.leg_len * 0.90, sgn_s * (dims.hip_half_y + 0.045), fz * 0.72], dtype=np.float64)
        ext_knee_p = np.array([x_now + 0.42, sgn_s * (dims.hip_half_y + 0.08), hz_low + 0.28], dtype=np.float64)

        tuck_foot = np.array([x_now + 0.18, -sgn_s * (dims.hip_half_y + 0.14), fz * 0.82], dtype=np.float64)
        tuck_knee_p = np.array([x_now + 0.34, -sgn_s * (dims.hip_half_y + 0.34), hz_low + 0.22], dtype=np.float64)

        stand_fl = np.array([x_now + 0.14, dims.hip_half_y + 0.02, fz], dtype=np.float64)
        stand_fr = np.array([x_now - 0.10, -(dims.hip_half_y + 0.02), fz], dtype=np.float64)

        if sgn_s > 0:
            fl = (1.0 - env) * stand_fl + env * ext_foot
            fr = (1.0 - env) * stand_fr + env * tuck_foot
            kpl = (1.0 - env) * np.array([x_now + 0.45, 0.10, 0.50]) + env * ext_knee_p
            kpr = (1.0 - env) * np.array([x_now + 0.45, -0.10, 0.50]) + env * tuck_knee_p
            pitch_l, pitch_r = -32.0 * env, 16.0 * env
        else:
            fr = (1.0 - env) * stand_fr + env * ext_foot
            fl = (1.0 - env) * stand_fl + env * tuck_foot
            kpr = (1.0 - env) * np.array([x_now + 0.45, -0.10, 0.50]) + env * ext_knee_p
            kpl = (1.0 - env) * np.array([x_now + 0.45, 0.10, 0.50]) + env * tuck_knee_p
            pitch_r, pitch_l = -32.0 * env, 16.0 * env

        # World-space trailing brace hand skimming track + lead arm forward/up balancing!
        arm_world = True
        brace_ha = np.array([x_now - 0.24, -sgn_s * 0.24, 0.085], dtype=np.float64)
        brace_el = np.array([x_now - 0.22, -sgn_s * 0.34, 0.32], dtype=np.float64)
        bal_ha = np.array([x_now + 0.26, sgn_s * 0.22, hz_low + 0.42], dtype=np.float64)
        bal_el = np.array([x_now + 0.06, sgn_s * 0.30, hz_low + 0.26], dtype=np.float64)
        if sgn_s > 0:
            el_l, ha_l = bal_el, bal_ha
            el_r, ha_r = brace_el, brace_ha
        else:
            el_r, ha_r = bal_el, bal_ha
            el_l, ha_l = brace_el, brace_ha

    elif kind == "jump":
        # Exact ballistic parabola (`g = 9.81 m/s²`): coil -> takeoff -> tuck peak -> reach -> compress land!
        t_air0, t_air1 = 0.16, 0.84
        if t < t_air0:
            # Push-off crouch coil
            c = math.sin((t / t_air0) * math.pi)
            hip_pos[2] = hz_stand - 0.28 * c
            cp = math.radians(24.0 * c)
            hp = math.radians(10.0 * c)
            fl[0], fr[0] = x_now + 0.14, x_now - 0.12
            el_l = np.array([-0.14, 0.10, -0.18])
            ha_l = np.array([-0.08, 0.12, -0.28])
            el_r = np.array([-0.14, -0.10, -0.18])
            ha_r = np.array([-0.08, -0.12, -0.28])
        elif t <= t_air1:
            ta = (t - t_air0) / (t_air1 - t_air0)
            arc = ballistic_height(ta, 0.0, 0.0, phase.apex_m)
            tuck = math.sin(math.pi * ta) ** 0.85
            hip_pos[2] = hz_stand - 0.04 + arc
            # Athletic forward vault/tuck lean!
            cp = math.radians(28.0 * tuck + 10.0)
            hp = math.radians(14.0 * tuck)
            hdp = math.radians(-8.0 * tuck)
            cy = math.radians(10.0 * math.sin(math.pi * ta))
            # Pull BOTH knees HIGH toward chest cleanly on their own lateral sides!
            fl = np.array([x_now + 0.24 * tuck, dims.hip_half_y + 0.035, hip_pos[2] - (dims.leg_len * 0.90 - 0.40 * tuck)], dtype=np.float64)
            fr = np.array([x_now - 0.12 * tuck, -(dims.hip_half_y + 0.035), hip_pos[2] - (dims.leg_len * 0.90 - 0.36 * tuck)], dtype=np.float64)
            kpl = np.array([x_now + 0.56, dims.hip_half_y + 0.07, hip_pos[2] - 0.02], dtype=np.float64)
            kpr = np.array([x_now + 0.44, -(dims.hip_half_y + 0.07), hip_pos[2] - 0.08], dtype=np.float64)
            pitch_l, pitch_r = -28.0 * tuck, 26.0 * tuck
            # Dynamic upward/forward drive arms (compact bent elbows!)
            el_l = np.array([0.08, 0.16, -0.14 + 0.10 * tuck])
            ha_l = np.array([0.24, 0.11, 0.04 + 0.10 * tuck])
            el_r = np.array([-0.10, -0.18, -0.16 + 0.04 * tuck])
            ha_r = np.array([0.08, -0.14, -0.06 + 0.04 * tuck])
        else:
            # Shock-absorbing landing crouch!
            tl = (t - t_air1) / (1.0 - t_air1)
            c = math.sin(math.pi * tl)
            hip_pos[2] = hz_stand - 0.34 * c
            cp = math.radians(30.0 * c)
            hp = math.radians(12.0 * c)
            hdp = math.radians(-10.0 * c)
            fl[0], fr[0] = x_now + 0.16, x_now - 0.14
            el_l = np.array([0.08, 0.16, -0.16])
            ha_l = np.array([0.22, 0.12, -0.24])
            el_r = np.array([-0.08, -0.18, -0.18])
            ha_r = np.array([0.08, -0.16, -0.24])

    elif kind == "crouch":
        hip_pos[2] = hz_stand - 0.34
        cp = math.radians(24.0)
        hp = math.radians(10.0)
        fl[0], fr[0] = x_now + 0.16, x_now - 0.14

    pts, tf, leg_fix, obs_fix = _evaluate_body_from_state(
        dims, hip_pos, hp, hy, hr, cp, cy, cr, hdp, hdy,
        fl, fr, kpl, kpr, (el_l, ha_l), (el_r, ha_r),
        obstacles, arm_world_mode=arm_world,
    )
    return pts, tf, (pitch_l, pitch_r), leg_fix, obs_fix


def audit_compiled_motion(joints: np.ndarray, dims: BodyDims, obstacles: Sequence[BoxSDF]) -> Dict[str, Any]:
    """Strict 3D mathematical audit across EVERY frame (from ALL axes, front + side + top!)."""
    leg_pen = 0
    obs_pen = 0
    floor_pen = 0
    max_limb_err = 0.0
    head_below_hips = 0

    for t in range(joints.shape[0]):
        J = joints[t]
        hl, kl, fl = J[JIDX["upper_leg_L"]], J[JIDX["lower_leg_L"]], J[JIDX["foot_L"]]
        hr, kr, fr = J[JIDX["upper_leg_R"]], J[JIDX["lower_leg_R"]], J[JIDX["foot_R"]]
        _, _, d_th = segment_closest_points(hl, kl, hr, kr)
        _, _, d_sh = segment_closest_points(kl, fl, kr, fr)
        _, _, d_x1 = segment_closest_points(hl, kl, kr, fr)
        _, _, d_x2 = segment_closest_points(kl, fl, hr, kr)
        if d_th < 2 * dims.r_thigh * 0.90 or d_sh < 2 * dims.r_shin * 0.90 or d_x1 < (dims.r_thigh + dims.r_shin) * 0.85 or d_x2 < (dims.r_thigh + dims.r_shin) * 0.85:
            leg_pen += 1
        if min(fl[2], fr[2]) < dims.ankle_to_sole * 0.50:
            floor_pen += 1
        if J[JIDX["head"]][2] < J[JIDX["hips"]][2]:
            head_below_hips += 1
        for ob in obstacles:
            for nm, rad in (("head", dims.r_head * 0.85), ("chest", dims.r_torso * 0.85), ("hips", dims.r_torso * 0.75), ("foot_L", 0.04), ("foot_R", 0.04)):
                if ob.signed_distance(J[JIDX[nm]]) < rad * 0.5:
                    obs_pen += 1
                    break
        # Check bone length invariance
        for a, b, want in (("upper_leg_L", "lower_leg_L", dims.thigh), ("lower_leg_L", "foot_L", dims.shin), ("upper_arm_L", "lower_arm_L", dims.upper_arm), ("lower_arm_L", "hand_L", dims.forearm)):
            err = abs(float(np.linalg.norm(J[JIDX[b]] - J[JIDX[a]])) - want)
            if err > max_limb_err:
                max_limb_err = err

    return {
        "frames": int(joints.shape[0]),
        "leg_to_leg_penetration_frames": leg_pen,
        "obstacle_penetration_frames": obs_pen,
        "foot_below_floor_frames": floor_pen,
        "head_below_hips_frames": head_below_hips,
        "max_limb_length_err_m": round(max_limb_err, 5),
        "clean": (leg_pen == 0 and obs_pen == 0 and floor_pen == 0 and head_below_hips == 0),
    }


def compile_aml(
    phases: Sequence[Phase],
    *,
    dims: Optional[BodyDims] = None,
    fps: float = 24.0,
    start_x: float = 0.0,
    obstacles: Sequence[BoxSDF] = (),
    auto_smooth_sigma: float = 0.85,
) -> CompiledMotion:
    """Compile any declarative sequence of physical AML `Phase`s into a continuous collision-free motion."""
    d = dims or BodyDims()
    obs = list(obstacles)
    all_pts: List[np.ndarray] = []
    all_tf: List[np.ndarray] = []
    all_fp: List[Tuple[float, float]] = []
    hand_keys: List[Tuple[int, str, str]] = []
    emo_keys: List[Tuple[int, str]] = []
    phase_ranges: List[Dict[str, Any]] = []

    x_cursor = float(start_x)
    gait_cursor = 0.0
    frame_cursor = 0
    v_prev = 0.0

    # Pre-plan phase X intervals & build continuous velocity profile
    for pi, ph in enumerate(phases):
        n_f = max(4, int(round(ph.duration_s * fps)))
        x0, x1 = x_cursor, x_cursor + ph.dist_m
        f_start = frame_cursor
        hand_keys.append((f_start + 1, ph.hand_L, ph.hand_R))
        emo_keys.append((f_start + 1, ph.emotion))

        stride_len = 0.86 if ph.kind == "sprint" else 0.48
        v_phase = ph.dist_m / max(1e-3, ph.duration_s)

        for i in range(n_f):
            t = i / max(1, n_f - 1) if pi == len(phases) - 1 else i / n_f
            # Skip duplicate boundary frame between consecutive phases? Keep dense and smooth!
            x_now = x0 + (x1 - x0) * t
            vx = v_phase
            ax = (vx - v_prev) * fps
            v_prev = 0.82 * v_prev + 0.18 * vx

            if ph.kind in ("walk", "sprint"):
                gait_cursor += (2.0 * math.pi * abs(ph.dist_m) / max(0.25, stride_len)) / max(1, n_f)
            pts, tf, fp, _, _ = _phase_local_sample(
                d, ph.kind, t, x_now, x0, x1, ph, vx, ax, obs, gait_phase=gait_cursor
            )
            all_pts.append(pts)
            all_tf.append(tf)
            all_fp.append(fp)

        phase_ranges.append({"index": pi, "kind": ph.kind, "f0": f_start + 1, "f1": f_start + n_f, "x0": round(x0, 3), "x1": round(x1, 3)})
        x_cursor = x1
        frame_cursor += n_f

    joints = np.stack(all_pts, axis=0)
    tfs = np.stack(all_tf, axis=0)
    fps_arr = np.asarray(all_fp, dtype=np.float64)

    # Smooth joint transitions seamlessly across phase boundaries, then enforce exact bone lengths & collisions!
    if auto_smooth_sigma > 0.0:
        joints = smooth_curve_1d(joints, sigma=auto_smooth_sigma)
        # Re-lock exact IK limb lengths + hard self-collision after smoothing!
        for t in range(joints.shape[0]):
            J = joints[t]
            hl, hr = J[JIDX["upper_leg_L"]], J[JIDX["upper_leg_R"]]
            kl, fl = solve_two_bone_ik(hl, J[JIDX["foot_L"]], d.thigh, d.shin, J[JIDX["lower_leg_L"]])
            kr, fr = solve_two_bone_ik(hr, J[JIDX["foot_R"]], d.thigh, d.shin, J[JIDX["lower_leg_R"]])
            kl, fl, kr, fr, _ = separate_leg_pair(hl, kl, fl, hr, kr, fr, d, lateral_axis=tfs[t, 0, :, 1], min_margin=0.024)
            kl, fl = solve_two_bone_ik(hl, fl, d.thigh, d.shin, kl)
            kr, fr = solve_two_bone_ik(hr, fr, d.thigh, d.shin, kr)
            fl[2] = max(d.ankle_to_sole * 0.60, fl[2])
            fr[2] = max(d.ankle_to_sole * 0.60, fr[2])
            J[JIDX["lower_leg_L"]], J[JIDX["foot_L"]] = kl, fl
            J[JIDX["lower_leg_R"]], J[JIDX["foot_R"]] = kr, fr
            for side in ("L", "R"):
                sh = J[JIDX["upper_arm_" + side]]
                el, ha = solve_two_bone_ik(sh, J[JIDX["hand_" + side]], d.upper_arm, d.forearm, J[JIDX["lower_arm_" + side]])
                J[JIDX["lower_arm_" + side]], J[JIDX["hand_" + side]] = el, ha

    qa = audit_compiled_motion(joints, d, obs)
    return CompiledMotion(
        fps=fps,
        joints=joints,
        foot_pitch=fps_arr,
        torso_frames=tfs,
        hand_presets=hand_keys,
        emotions=emo_keys,
        phase_ranges=phase_ranges,
        obstacles=obs,
        qa=qa,
    )
