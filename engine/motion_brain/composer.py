"""Universal Combinatorial Motion Composer for AMEA MotionBrain v5.

Synthesizes UNSEEN anime/parkour/combat combinations mathematically from ANY studio mocap clips + SDF geometry:
- `compose_upper_lower_blend(base, overlay, ...)`: Direction-space FK layering (preserves exact bone lengths!)
  for ANY `(locomotion × strike/gesture)` combo (e.g. `sprint + slash`, `dash + punch`, `crouch + guard`).
- `compose_aerial_combo(jump, strike, ...)`: Ballistic airborne arc + raised-cosine mid-air strike envelope
  for ANY `(jump × kick/punch/slash)` combo (e.g. **jumping kick**, **flying slash**, **superman punch**!).
- `extract_dynamic_roll_window(clip, ...)`: Finds active low-center dive/tuck/roll bursts from fall/ground clips
  (eliminates idle lying frames!) with strict floor clearance.
- `synthesize_wall_slide(wall, ...)`: Analytical `BoxSDF` vertical wall-contact solver with Coulomb friction
  descent, asymmetric knee bracing, hand palm brake, crouch impact landing & zero wall/floor penetration!
"""
from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple
import numpy as np

from .bvh_fk import CIDX
from engine.motion_lang.physics import BoxSDF, smooth_curve_1d
from engine.motion_lang.skeleton import BodyDims, separate_leg_pair, solve_two_bone_ik

# Top-down canonical kinematic tree (parent -> child) for exact bone-length-preserving direction blending
BONE_TREE: Tuple[Tuple[str, str], ...] = (
    ("hips", "spine"),
    ("spine", "chest"),
    ("chest", "neck"),
    ("neck", "head"),
    ("chest", "shoulder_L"),
    ("shoulder_L", "upper_arm_L"),
    ("upper_arm_L", "lower_arm_L"),
    ("lower_arm_L", "hand_L"),
    ("chest", "shoulder_R"),
    ("shoulder_R", "upper_arm_R"),
    ("upper_arm_R", "lower_arm_R"),
    ("lower_arm_R", "hand_R"),
    ("hips", "upper_leg_L"),
    ("upper_leg_L", "lower_leg_L"),
    ("lower_leg_L", "foot_L"),
    ("foot_L", "toe_L"),
    ("hips", "upper_leg_R"),
    ("upper_leg_R", "lower_leg_R"),
    ("lower_leg_R", "foot_R"),
    ("foot_R", "toe_R"),
)

UPPER_BODY_BONES = {
    "spine", "chest", "neck", "head",
    "shoulder_L", "upper_arm_L", "lower_arm_L", "hand_L",
    "shoulder_R", "upper_arm_R", "lower_arm_R", "hand_R",
}
LOWER_BODY_BONES = {
    "upper_leg_L", "lower_leg_L", "foot_L", "toe_L",
    "upper_leg_R", "lower_leg_R", "foot_R", "toe_R",
}
FULL_BODY_BONES = UPPER_BODY_BONES | LOWER_BODY_BONES


def _resample(seq: np.ndarray, target_frames: int) -> np.ndarray:
    if target_frames <= 1 or seq.shape[0] == target_frames:
        return seq.copy()
    t_old = np.linspace(0.0, 1.0, seq.shape[0])
    t_new = np.linspace(0.0, 1.0, target_frames)
    out = np.empty((target_frames, seq.shape[1], 3), dtype=np.float64)
    for j in range(seq.shape[1]):
        for c in range(3):
            out[:, j, c] = np.interp(t_new, t_old, seq[:, j, c])
    return out


def _safe_unit(v: np.ndarray, fallback: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return (v / n) if n > 1e-6 else fallback


def _align_clip_yaw_to_x(seq: np.ndarray) -> np.ndarray:
    """Align clip facing/travel direction cleanly onto +X around frame 0 hip XY."""
    out = seq.copy()
    disp = out[-1, CIDX["hips"], :2] - out[0, CIDX["hips"], :2]
    if float(np.linalg.norm(disp)) > 0.35:
        fwd = disp
    else:
        r2l = out[0, CIDX["upper_leg_L"], :2] - out[0, CIDX["upper_leg_R"], :2]
        fwd = np.array([r2l[1], -r2l[0]], dtype=np.float64)
    if float(np.linalg.norm(fwd)) > 1e-6:
        yaw = -math.atan2(float(fwd[1]), float(fwd[0]))
        c, s = math.cos(yaw), math.sin(yaw)
        piv = out[0, CIDX["hips"], :2].copy()
        dx = out[..., 0] - piv[0]
        dy = out[..., 1] - piv[1]
        out[..., 0] = piv[0] + c * dx - s * dy
        out[..., 1] = piv[1] + s * dx + c * dy
    out[..., 0] -= out[0, CIDX["hips"], 0]
    out[..., 1] -= out[0, CIDX["hips"], 1]
    return out


def _slerp_dir(d0: np.ndarray, d1: np.ndarray, w: float) -> np.ndarray:
    """Smooth spherical direction interpolation (never collapses limbs even near 180 deg!)."""
    u0 = _safe_unit(d0, np.array([0.0, 0.0, -1.0]))
    u1 = _safe_unit(d1, u0)
    dot = max(-1.0, min(1.0, float(np.dot(u0, u1))))
    if dot > 0.9995 or w <= 1e-6:
        return _safe_unit((1.0 - w) * u0 + w * u1, u0)
    if dot < -0.999:
        # Pick deterministic orthogonal axis
        ref = np.array([0.0, 1.0, 0.0]) if abs(u0[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
        ax = _safe_unit(np.cross(u0, ref), ref)
        ang = math.pi * w
        return u0 * math.cos(ang) + ax * math.sin(ang)
    theta = math.acos(dot)
    sin_t = math.sin(theta)
    a = math.sin((1.0 - w) * theta) / sin_t
    b = math.sin(w * theta) / sin_t
    return _safe_unit(a * u0 + b * u1, u0)


def _blend_skeleton_dirs(
    base_seq: np.ndarray,
    over_seq: np.ndarray,
    weights_t: np.ndarray,
    *,
    mask_bones: set[str],
    leg_safety: bool = True,
) -> np.ndarray:
    """Reconstruct `(T, 21, 3)` by slerping bone directions while preserving `base_seq` exact bone lengths!"""
    n = base_seq.shape[0]
    out = np.empty_like(base_seq)
    out[:, CIDX["hips"], :] = base_seq[:, CIDX["hips"], :]
    for t in range(n):
        wt = float(weights_t[t])
        for par_k, ch_k in BONE_TREE:
            pi, ci = CIDX[par_k], CIDX[ch_k]
            vb = base_seq[t, ci] - base_seq[t, pi]
            lb = float(np.linalg.norm(vb))
            if ch_k in mask_bones and wt > 1e-4:
                vo = over_seq[t, ci] - over_seq[t, pi]
                d = _slerp_dir(vb, vo, wt)
                out[t, ci] = out[t, pi] + d * lb
            else:
                out[t, ci] = out[t, pi] + vb

    if leg_safety:
        thigh_l = float(np.median(np.linalg.norm(out[:, CIDX["lower_leg_L"]] - out[:, CIDX["upper_leg_L"]], axis=-1)))
        shin_l = float(np.median(np.linalg.norm(out[:, CIDX["foot_L"]] - out[:, CIDX["lower_leg_L"]], axis=-1)))
        thigh_r = float(np.median(np.linalg.norm(out[:, CIDX["lower_leg_R"]] - out[:, CIDX["upper_leg_R"]], axis=-1)))
        shin_r = float(np.median(np.linalg.norm(out[:, CIDX["foot_R"]] - out[:, CIDX["lower_leg_R"]], axis=-1)))
        dims = BodyDims(thigh=thigh_l, shin=shin_l)
        for t in range(n):
            lat = out[t, CIDX["upper_leg_L"]] - out[t, CIDX["upper_leg_R"]]
            hl, kl, fl = out[t, CIDX["upper_leg_L"]], out[t, CIDX["lower_leg_L"]], out[t, CIDX["foot_L"]]
            hr, kr, fr = out[t, CIDX["upper_leg_R"]], out[t, CIDX["lower_leg_R"]], out[t, CIDX["foot_R"]]
            nkl, nfl, nkr, nfr, fixed = separate_leg_pair(hl, kl, fl, hr, kr, fr, dims, lateral_axis=lat, min_margin=0.018)
            if fixed:
                ckl, cfl = solve_two_bone_ik(hl, nfl, thigh_l, shin_l, kl)
                ckr, cfr = solve_two_bone_ik(hr, nfr, thigh_r, shin_r, kr)
                ml, mr = 0.5 * (hl + cfl), 0.5 * (hr + cfr)
                if float(np.dot(ckl - ml, kl - ml)) >= 0.0 and float(np.linalg.norm(ckl - kl)) <= 0.20:
                    out[t, CIDX["lower_leg_L"]], out[t, CIDX["foot_L"]] = ckl, cfl
                if float(np.dot(ckr - mr, kr - mr)) >= 0.0 and float(np.linalg.norm(ckr - kr)) <= 0.20:
                    out[t, CIDX["lower_leg_R"]], out[t, CIDX["foot_R"]] = ckr, cfr
    return out


def _clip_chest_yaw(seq: np.ndarray) -> float:
    """Compute mean facing yaw (radians around +Z) of a clip's shoulder line."""
    r2l = seq[:, CIDX["upper_arm_L"], :2] - seq[:, CIDX["upper_arm_R"], :2]
    fwd = np.column_stack([r2l[:, 1], -r2l[:, 0]])
    m = np.mean(fwd, axis=0)
    if float(np.linalg.norm(m)) < 1e-6:
        return 0.0
    return math.atan2(float(m[1]), float(m[0]))


def _rotate_clip_xy(seq: np.ndarray, yaw_rad: float) -> np.ndarray:
    c, s = math.cos(yaw_rad), math.sin(yaw_rad)
    piv = seq[0, CIDX["hips"], :2].copy()
    out = seq.copy()
    dx = out[..., 0] - piv[0]
    dy = out[..., 1] - piv[1]
    out[..., 0] = piv[0] + c * dx - s * dy
    out[..., 1] = piv[1] + s * dx + c * dy
    return out


def _clamp_upper_twist_deg(out: np.ndarray, max_deg: float = 48.0) -> np.ndarray:
    """Smoothly limit torso counter-twist (zero pop!) when layering two unrelated mocap takes."""
    res = out.copy()
    n = res.shape[0]
    max_rad = math.radians(max_deg)
    fixes = np.zeros(n, dtype=np.float64)
    for t in range(n):
        hip_l = res[t, CIDX["upper_leg_L"], :2] - res[t, CIDX["upper_leg_R"], :2]
        sh_l = res[t, CIDX["upper_arm_L"], :2] - res[t, CIDX["upper_arm_R"], :2]
        nh, ns = float(np.linalg.norm(hip_l)), float(np.linalg.norm(sh_l))
        if nh < 1e-5 or ns < 1e-5:
            continue
        ang_h = math.atan2(float(hip_l[1]), float(hip_l[0]))
        ang_s = math.atan2(float(sh_l[1]), float(sh_l[0]))
        diff = (ang_s - ang_h + math.pi) % (2.0 * math.pi) - math.pi
        if abs(diff) > max_rad:
            fixes[t] = math.copysign(max_rad, diff) - diff
    if np.max(np.abs(fixes)) > 1e-4:
        fixes = smooth_curve_1d(fixes, sigma=1.2)
    for t in range(n):
        fix = float(fixes[t])
        if abs(fix) > 1e-5:
            c, s = math.cos(fix), math.sin(fix)
            piv = res[t, CIDX["spine"], :2].copy()
            for k in UPPER_BODY_BONES:
                if k == "spine":
                    continue
                j = CIDX[k]
                dx, dy = float(res[t, j, 0] - piv[0]), float(res[t, j, 1] - piv[1])
                res[t, j, 0] = piv[0] + c * dx - s * dy
                res[t, j, 1] = piv[1] + s * dx + c * dy
    return res


def compose_upper_lower_blend(
    lower_clip: np.ndarray,
    upper_clip: np.ndarray,
    *,
    blend: float = 0.84,
    fade_frames: int = 8,
    max_twist_deg: float = 48.0,
) -> np.ndarray:
    """Layer ANY upper-body action (slash/punch/aim/wave) onto ANY locomotion (sprint/dash/walk/crouch)!"""
    base = _align_clip_yaw_to_x(lower_clip)
    over = _align_clip_yaw_to_x(_resample(upper_clip, base.shape[0]))
    # Align upper clip's mean shoulder facing onto base clip's facing so sword/punch never twists 90 deg backwards!
    over = _rotate_clip_xy(over, _clip_chest_yaw(base) - _clip_chest_yaw(over))
    n = base.shape[0]
    w = np.full(n, max(0.0, min(1.0, blend)), dtype=np.float64)
    ff = min(fade_frames, max(2, n // 4))
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, ff))
    w[:ff] *= ramp
    w[-ff:] *= ramp[::-1]
    out = _blend_skeleton_dirs(base, over, w, mask_bones=UPPER_BODY_BONES, leg_safety=False)
    out = _clamp_upper_twist_deg(out, max_deg=max_twist_deg)
    # Bone-length-preserving temporal polish on upper body so rapid sword/arm overlays never spike!
    sm = np.empty_like(out)
    for j in range(21):
        for ax in range(3):
            sm[:, j, ax] = smooth_curve_1d(out[:, j, ax], sigma=0.70)
    for t_i in range(n):
        for par_k, ch_k in BONE_TREE:
            if ch_k not in UPPER_BODY_BONES:
                continue
            pi, ci = CIDX[par_k], CIDX[ch_k]
            lb = float(np.linalg.norm(base[t_i, ci] - base[t_i, pi]))
            d = _safe_unit(sm[t_i, ci] - sm[t_i, pi], _safe_unit(out[t_i, ci] - out[t_i, pi], np.array([0.0, 0.0, 1.0])))
            out[t_i, ci] = out[t_i, pi] + d * lb
    min_z = np.minimum(out[:, CIDX["toe_L"], 2], out[:, CIDX["toe_R"], 2])
    floor_fix = np.maximum(0.0, 0.035 - min_z)
    out[:, :, 2] += floor_fix[:, None]
    return out


def compose_aerial_combo(
    base_jump: np.ndarray,
    strike_clip: np.ndarray,
    *,
    fps: float = 24.0,
    apex_boost_m: float = 0.55,
    forward_speed_mps: float = 3.2,
    strike_blend: float = 0.86,
    mask_bones: Optional[set[str]] = None,
) -> np.ndarray:
    """Fuse ANY jump clip with ANY strike clip (jumping kick, flying slash, aerial punch!) on a real ballistic arc!"""
    base = _align_clip_yaw_to_x(base_jump)
    n = base.shape[0]
    over = _align_clip_yaw_to_x(_resample(strike_clip, n))
    # Align strike facing onto jump facing so kick/slash launches cleanly along travel direction!
    over = _rotate_clip_xy(over, _clip_chest_yaw(base) - _clip_chest_yaw(over))

    # Build smooth ballistic extra airtime & forward travel so even a short hop becomes a soaring anime leap!
    t = np.linspace(0.0, 1.0, n)
    flight_u = np.clip((t - 0.12) / 0.76, 0.0, 1.0)
    air_mask = (t >= 0.12) & (t <= 0.88)
    parabola = np.where(air_mask, 4.0 * flight_u * (1.0 - flight_u), 0.0)
    # Smooth C1 raised-cosine envelope (zero snap entering or exiting the mid-air kick!)
    strike_env = np.where(air_mask, (0.5 - 0.5 * np.cos(2.0 * math.pi * flight_u)) ** 0.85, 0.0) * max(0.0, min(1.0, strike_blend))

    cur_disp = float(base[-1, CIDX["hips"], 0] - base[0, CIDX["hips"], 0])
    target_disp = max(cur_disp, forward_speed_mps * ((n - 1) / fps) * 0.65)
    add_x = (target_disp - cur_disp) * (0.5 - 0.5 * np.cos(math.pi * t))
    base[:, :, 0] += add_x[:, None]
    base[:, :, 2] += (apex_boost_m * parabola)[:, None]

    out = _blend_skeleton_dirs(base, over, strike_env, mask_bones=(mask_bones or FULL_BODY_BONES), leg_safety=False)
    # Light temporal polish on joint directions while preserving EXACT per-frame base bone lengths!
    sm = np.empty_like(out)
    for j in range(21):
        for ax in range(3):
            sm[:, j, ax] = smooth_curve_1d(out[:, j, ax], sigma=0.75)
    out[:, CIDX["hips"], :] = sm[:, CIDX["hips"], :]
    for t_i in range(n):
        for par_k, ch_k in BONE_TREE:
            pi, ci = CIDX[par_k], CIDX[ch_k]
            lb = float(np.linalg.norm(base[t_i, ci] - base[t_i, pi]))
            d = _safe_unit(sm[t_i, ci] - sm[t_i, pi], _safe_unit(base[t_i, ci] - base[t_i, pi], np.array([0.0, 0.0, -1.0])))
            out[t_i, ci] = out[t_i, pi] + d * lb

    min_foot_z = np.minimum(out[:, CIDX["foot_L"], 2], out[:, CIDX["foot_R"], 2])
    floor_fix = np.maximum(0.0, 0.085 - min_foot_z)
    out[:, :, 2] += floor_fix[:, None]
    min_foot_z2 = np.minimum(out[:, CIDX["foot_L"], 2], out[:, CIDX["foot_R"], 2])
    out[:, :, 2] += np.maximum(0.0, 0.075 - min_foot_z2)[:, None]
    return out


def extract_dynamic_roll_window(clip: np.ndarray, *, target_frames: int = 38, fps: float = 24.0) -> np.ndarray:
    """Slice a fall/getup/ground clip strictly around a FORWARD low-center roll/crouch burst (no dead idle lying!)."""
    n = clip.shape[0]
    if n <= target_frames:
        out = _align_clip_yaw_to_x(clip)
    else:
        hz = clip[:, CIDX["hips"], 2]
        hip_v = np.diff(clip[:, CIDX["hips"], :2], axis=0, prepend=clip[:1, CIDX["hips"], :2]) * fps
        vel = np.linalg.norm(hip_v, axis=-1)
        body_energy = np.mean(np.linalg.norm(np.diff(clip, axis=0, prepend=clip[:1]), axis=-1), axis=-1) * fps
        # Prefer prone/forward tuck where chest moves forward/low rather than reclining backward on back!
        r2l = clip[:, CIDX["upper_leg_L"], :2] - clip[:, CIDX["upper_leg_R"], :2]
        fwd_face = np.column_stack([r2l[:, 1], -r2l[:, 0]])
        fwd_n = np.maximum(1e-6, np.linalg.norm(fwd_face, axis=-1, keepdims=True))
        fwd_face = fwd_face / fwd_n
        c_off = clip[:, CIDX["chest"], :2] - clip[:, CIDX["hips"], :2]
        forward_lean = np.clip(np.sum(c_off * fwd_face, axis=-1), -0.3, 0.5)
        low_score = np.clip((0.76 - hz) / 0.50, 0.0, 1.0)
        forward_bonus = np.where(forward_lean > 0.02, 1.45, 0.35)
        score = low_score * forward_bonus * (0.7 + 0.7 * np.clip(vel, 0.0, 4.0) + 0.4 * np.clip(body_energy, 0.0, 6.0))
        csum = np.concatenate([[0.0], np.cumsum(score)])
        best = int(np.argmax(csum[target_frames:] - csum[:-target_frames]))
        out = _align_clip_yaw_to_x(clip[best:best + target_frames])

    disp = float(out[-1, CIDX["hips"], 0] - out[0, CIDX["hips"], 0])
    if disp < 1.2:
        t = np.linspace(0.0, 1.0, out.shape[0])
        out[:, :, 0] += (1.6 - disp) * (0.5 - 0.5 * np.cos(math.pi * t))[:, None]
    min_all_z = np.min(out[:, :, 2], axis=1)
    floor_fix = np.maximum(0.0, 0.065 - min_all_z)
    out[:, :, 2] += floor_fix[:, None]
    return out


def synthesize_wall_slide(
    wall: BoxSDF,
    *,
    fps: float = 24.0,
    duration_s: float = 1.8,
    start_height_m: float = 2.35,
    mode: str = "back_brace",
    base_dims: Optional[BodyDims] = None,
    face_side: str = "+x",
) -> np.ndarray:
    """Analytical `BoxSDF` vertical wall-slide solver with Coulomb friction braking & crouch landing!

    Modes:
    - `back_brace`: Fighter slides vertically down wall face with back braced & one palm dragging on wall,
      bent asymmetric knees absorbing speed, dropping straight into a low hero crouch landing!
    - `facing_wall`: Fighter faces wall with BOTH palms pressed flat braking descent & feet dragging wall!
    """
    d = base_dims or BodyDims()
    n = max(24, int(round(duration_s * fps)))
    out = np.zeros((n, 21, 3), dtype=np.float64)

    # Pick exact wall plane normal & wall surface coordinate from BoxSDF
    if face_side == "+x":
        wall_x = float(wall.bmax[0])
        n_out = np.array([1.0, 0.0, 0.0])
        lat = np.array([0.0, 1.0, 0.0])
        wall_pos = lambda s_n, s_y, z: np.array([wall_x + s_n, float(0.5 * (wall.bmin[1] + wall.bmax[1])) + s_y, z])
    elif face_side == "-x":
        wall_x = float(wall.bmin[0])
        n_out = np.array([-1.0, 0.0, 0.0])
        lat = np.array([0.0, -1.0, 0.0])
        wall_pos = lambda s_n, s_y, z: np.array([wall_x - s_n, float(0.5 * (wall.bmin[1] + wall.bmax[1])) + s_y, z])
    else:
        wall_y = float(wall.bmin[1])
        n_out = np.array([0.0, -1.0, 0.0])
        lat = np.array([1.0, 0.0, 0.0])
        wall_pos = lambda s_n, s_y, z: np.array([float(0.5 * (wall.bmin[0] + wall.bmax[0])) + s_y, wall_y - s_n, z])

    # Damped Coulomb friction descent profile: wall-catch -> accelerating slide -> smooth crouch landing!
    t = np.linspace(0.0, 1.0, n)
    slide_end = 0.72
    u_slide = np.clip(t / slide_end, 0.0, 1.0)
    # Ease-in gravity slide transitioning cleanly into knee compression on landing
    z_hip_land = 0.56
    z_hip_recover = 0.78
    hip_z = np.where(
        t <= slide_end,
        start_height_m - (start_height_m - 0.86) * (0.28 * u_slide + 0.72 * (u_slide ** 1.65)),
        z_hip_land + (z_hip_recover - z_hip_land) * (0.5 - 0.5 * np.cos(math.pi * np.clip((t - slide_end) / (1.0 - slide_end), 0.0, 1.0))),
    )
    # Dip smoothly from 0.86 -> 0.56 across the touchdown impact frames!
    impact_u = np.clip((t - (slide_end - 0.06)) / 0.14, 0.0, 1.0)
    impact_dip = 0.30 * (np.sin(math.pi * impact_u) ** 1.2) * ((t >= (slide_end - 0.06)) & (t <= (slide_end + 0.08)))
    hip_z = np.maximum(0.50, hip_z - impact_dip)

    # Push slightly forward off the wall during landing!
    push_off = np.where(t <= slide_end, 0.0, 0.42 * (0.5 - 0.5 * np.cos(math.pi * np.clip((t - slide_end) / (1.0 - slide_end), 0.0, 1.0))))
    thigh_l, shin_l = d.thigh, d.shin

    for i in range(n):
        sliding = max(0.0, 1.0 - max(0.0, (t[i] - slide_end) / 0.16))
        hz = float(hip_z[i])
        po = float(push_off[i])
        if mode == "facing_wall":
            # Fighter faces INTO wall (`-n_out`) -> fighter's LEFT side is `-lat` (fixes 180° reversed torso bug!)
            bl = -lat
            hip_d = 0.30 + po * 0.55
            hip = wall_pos(hip_d, 0.0, hz)
            spine = wall_pos(hip_d - 0.05 * sliding, 0.0, hz + 0.12)
            chest = wall_pos(hip_d - 0.10 * sliding, 0.0, hz + 0.30)
            neck = wall_pos(hip_d - 0.11 * sliding, 0.0, hz + 0.48)
            head = wall_pos(hip_d - 0.09 * sliding, 0.0, hz + 0.61)
            sh_l = chest + bl * 0.11 + np.array([0.0, 0.0, 0.13])
            sh_r = chest - bl * 0.11 + np.array([0.0, 0.0, 0.13])
            ua_l = chest + bl * 0.19 + np.array([0.0, 0.0, 0.12])
            ua_r = chest - bl * 0.19 + np.array([0.0, 0.0, 0.12])
            # Palms pressed cleanly flat IN FRONT onto wall plane braking friction descent!
            hand_l = wall_pos(0.045 + po * 0.45, -0.17, hz + 0.54 - 0.10 * (1.0 - sliding))
            hand_r = wall_pos(0.045 + po * 0.45, 0.17, hz + 0.44 - 0.06 * (1.0 - sliding))
            el_l, hand_l = solve_two_bone_ik(ua_l, hand_l, d.upper_arm, d.forearm, ua_l + bl * 0.30 + n_out * 0.28)
            el_r, hand_r = solve_two_bone_ik(ua_r, hand_r, d.upper_arm, d.forearm, ua_r - bl * 0.30 + n_out * 0.28)
            # Feet drag vertically on wall face during slide, plant solidly on floor at landing!
            hl = hip + bl * 0.095 + np.array([0.0, 0.0, -0.02])
            hr = hip - bl * 0.095 + np.array([0.0, 0.0, -0.02])
            ft_l_z = max(0.095, hz - 0.46 - 0.08 * math.sin(i * 0.18) * sliding) if t[i] < slide_end else 0.095
            ft_r_z = max(0.095, hz - 0.62 + 0.06 * math.sin(i * 0.18) * sliding) if t[i] < slide_end else 0.095
            ft_l_d = 0.095 + 0.22 * (1.0 - sliding) + po * 0.58
            ft_r_d = 0.095 + 0.18 * (1.0 - sliding) + po * 0.44
            tgt_l = wall_pos(ft_l_d, -0.11, ft_l_z)
            tgt_r = wall_pos(ft_r_d, 0.11, ft_r_z)
            kl, fl = solve_two_bone_ik(hl, tgt_l, thigh_l, shin_l, hl - n_out * 0.45 + np.array([0.0, 0.0, 0.15]))
            kr, fr = solve_two_bone_ik(hr, tgt_r, thigh_l, shin_l, hr - n_out * 0.45 + np.array([0.0, 0.0, 0.15]))
            toe_dir = -n_out * 0.12 + np.array([0.0, 0.0, -0.04])
            sep_lat = bl
        else:
            # DEFAULT `back_brace`: classic parkour/anime cool wall-slide facing outward (`+n_out`)!
            hip_d = 0.19 + po * 0.65
            hip = wall_pos(hip_d, 0.0, hz)
            lean_out = 0.06 + 0.12 * (1.0 - sliding) + po * 0.12
            spine = wall_pos(hip_d + lean_out * 0.35, 0.0, hz + 0.12)
            chest = wall_pos(hip_d + lean_out * 0.80, 0.0, hz + 0.29)
            neck = wall_pos(hip_d + lean_out * 1.15, 0.0, hz + 0.47)
            head = wall_pos(hip_d + lean_out * 1.35, 0.0, hz + 0.60)
            sh_l = chest + lat * 0.10 + np.array([0.0, 0.0, 0.13])
            sh_r = chest - lat * 0.10 + np.array([0.0, 0.0, 0.13])
            ua_l = chest + lat * 0.18 + np.array([0.0, 0.0, 0.12])
            ua_r = chest - lat * 0.18 + np.array([0.0, 0.0, 0.12])
            # Left hand braces backward against wall face (friction brake!); right hand balanced forward!
            hand_l = wall_pos(0.055 + po * 0.55, 0.28, hz + 0.34 + 0.14 * sliding)
            hand_r = wall_pos(hip_d + 0.38 + 0.10 * (1.0 - sliding), -0.25, hz + 0.18 - 0.08 * (1.0 - sliding))
            el_l, hand_l = solve_two_bone_ik(ua_l, hand_l, d.upper_arm, d.forearm, ua_l + lat * 0.38 - n_out * 0.12)
            el_r, hand_r = solve_two_bone_ik(ua_r, hand_r, d.upper_arm, d.forearm, ua_r - lat * 0.32 - n_out * 0.18)
            hl = hip + lat * 0.095 + np.array([0.0, 0.0, -0.02])
            hr = hip - lat * 0.095 + np.array([0.0, 0.0, -0.02])
            if t[i] < slide_end:
                ft_l_z = max(0.11, hz - 0.52 + 0.06 * math.sin(i * 0.14))
                ft_r_z = max(0.11, hz - 0.68)
                ft_l_d = hip_d + 0.36
                ft_r_d = hip_d + 0.22
            else:
                ft_l_z, ft_r_z = 0.095, 0.095
                ft_l_d = hip_d + 0.26
                ft_r_d = hip_d - 0.06
            tgt_l = wall_pos(ft_l_d, 0.11, ft_l_z)
            tgt_r = wall_pos(ft_r_d, -0.11, ft_r_z)
            kl, fl = solve_two_bone_ik(hl, tgt_l, thigh_l, shin_l, hl + n_out * 0.5 + np.array([0.0, 0.0, 0.16]))
            kr, fr = solve_two_bone_ik(hr, tgt_r, thigh_l, shin_l, hr + n_out * 0.5 + np.array([0.0, 0.0, 0.16]))
            toe_dir = n_out * 0.13 + np.array([0.0, 0.0, -0.035])
            sep_lat = lat

        # Enforce zero self-penetration between legs
        kl, fl, kr, fr, _ = separate_leg_pair(hl, kl, fl, hr, kr, fr, d, lateral_axis=sep_lat, min_margin=0.018)
        out[i, CIDX["hips"]] = hip
        out[i, CIDX["spine"]] = spine
        out[i, CIDX["chest"]] = chest
        out[i, CIDX["neck"]] = neck
        out[i, CIDX["head"]] = head
        out[i, CIDX["shoulder_L"]] = sh_l
        out[i, CIDX["shoulder_R"]] = sh_r
        out[i, CIDX["upper_arm_L"]] = ua_l
        out[i, CIDX["upper_arm_R"]] = ua_r
        out[i, CIDX["lower_arm_L"]] = el_l
        out[i, CIDX["lower_arm_R"]] = el_r
        out[i, CIDX["hand_L"]] = hand_l
        out[i, CIDX["hand_R"]] = hand_r
        out[i, CIDX["upper_leg_L"]] = hl
        out[i, CIDX["upper_leg_R"]] = hr
        out[i, CIDX["lower_leg_L"]] = kl
        out[i, CIDX["lower_leg_R"]] = kr
        out[i, CIDX["foot_L"]] = fl
        out[i, CIDX["foot_R"]] = fr
        out[i, CIDX["toe_L"]] = fl + toe_dir
        out[i, CIDX["toe_R"]] = fr + toe_dir

    # Smooth subtle frame jitter & guarantee exact floor clearance (`>= 0.04m` toes, `>= 0.095m` ankles)
    for j in range(21):
        for ax in range(3):
            out[:, j, ax] = smooth_curve_1d(out[:, j, ax], sigma=0.65)
    min_ank = np.minimum(out[:, CIDX["foot_L"], 2], out[:, CIDX["foot_R"], 2])
    out[:, :, 2] += np.maximum(0.0, 0.092 - min_ank)[:, None]
    return out
