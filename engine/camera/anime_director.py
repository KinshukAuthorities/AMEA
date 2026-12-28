"""Multi-angle anime shot director (cuts seamlessly between ALL anime camera perspectives per beat).

Never locks a whole scene to one static side camera or one locked back camera: given a list of
`shots` spanning frames `[f0, f1]`, `build_anime_shot_sequence()` drives a single Blender camera
across face close-ups, front hero charges, over-the-shoulder back chases, side tracking profiles,
angled 3/4 Dutch shots, low up-shots, high overviews, wide establishing vistas, and orbits — with
per-shot Euler unwrapping and hard-cut tangent clamping so cameras never spin or smear across cuts.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

ANIME_SHOT_TYPES: Tuple[str, ...] = (
    "establishing_wide",
    "face_closeup",
    "front_hero",
    "back_chase",
    "side_track",
    "angle_3q",
    "low_up",
    "high_overview",
    "orbit",
)


def validate_shot_plan(shots: Sequence[Dict[str, Any]], frame_end: int | None = None) -> List[str]:
    """Validate a declarative multi-angle shot list before baking inside Blender."""
    errs: List[str] = []
    if not shots:
        return ["shot plan cannot be empty"]
    for idx, sh in enumerate(shots):
        typ = str(sh.get("type", ""))
        if typ not in ANIME_SHOT_TYPES:
            errs.append(f"shot[{idx}]: unknown type {typ!r} (valid: {ANIME_SHOT_TYPES})")
        f0 = int(sh.get("f0", 0))
        f1 = int(sh.get("f1", 0))
        if f0 < 1 or f1 < f0:
            errs.append(f"shot[{idx}]: invalid frame range [{f0}, {f1}]")
        if frame_end is not None and f1 > frame_end:
            errs.append(f"shot[{idx}]: f1={f1} exceeds frame_end={frame_end}")
    return errs


def compute_shot_offset(
    shot: Dict[str, Any],
    u: float,
    yaw_rad: float,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], float, float]:
    """Return `(cam_offset_xyz, target_offset_xyz, lens_mm, dutch_deg)` relative to actor root & facing.

    Rest convention matches AMEA / VRM humanoids: forward = (sin(yaw), -cos(yaw), 0),
    right = (-cos(yaw), -sin(yaw), 0), up = (0, 0, 1).
    """
    typ = str(shot["type"])
    sgn = float(shot.get("side", 1.0))  # +1 right, -1 left
    dist = float(shot.get("dist", 0.0))
    u = max(0.0, min(1.0, float(u)))
    u_e = u * u * (3.0 - 2.0 * u)

    fwd_x, fwd_y = math.sin(yaw_rad), -math.cos(yaw_rad)
    rgt_x, rgt_y = -math.cos(yaw_rad), -math.sin(yaw_rad)

    def _rel(f: float, r: float, z: float) -> Tuple[float, float, float]:
        return (fwd_x * f + rgt_x * r, fwd_y * f + rgt_y * r, z)

    if typ == "establishing_wide":
        d = dist or 12.5
        return _rel(-d + 1.8 * u_e, sgn * 3.8, 3.6 - 0.6 * u_e), _rel(3.5, 0.0, 0.8), float(shot.get("lens", 26.0)), float(shot.get("dutch", 0.0))
    if typ == "face_closeup":
        d = dist or 0.92
        return _rel(d, sgn * 0.24, 0.62), _rel(0.05, 0.0, 0.56), float(shot.get("lens", 62.0)), float(shot.get("dutch", sgn * 4.0))
    if typ == "front_hero":
        d = dist or 3.6
        return _rel(d - 0.5 * u_e, sgn * 0.85, -0.05 + 0.12 * u_e), _rel(0.0, 0.0, 0.42), float(shot.get("lens", 30.0)), float(shot.get("dutch", -sgn * 4.0))
    if typ == "back_chase":
        d = dist or 5.4
        return _rel(-d, sgn * 0.95, 1.35), _rel(3.2, 0.0, 0.68), float(shot.get("lens", 27.0)), float(shot.get("dutch", 0.0))
    if typ == "side_track":
        d = dist or 5.2
        return _rel(0.4 - 0.8 * u, sgn * d, 0.42), _rel(0.35, 0.0, 0.36), float(shot.get("lens", 35.0)), float(shot.get("dutch", 0.0))
    if typ == "angle_3q":
        d = dist or 4.6
        return _rel(d * (0.58 - 0.12 * u), sgn * d * 0.82, 0.55 + 0.15 * u), _rel(0.25, 0.0, 0.38), float(shot.get("lens", 34.0)), float(shot.get("dutch", sgn * 5.0))
    if typ == "low_up":
        d = dist or 4.4
        return _rel(d * 0.45, sgn * d * 0.72, -0.78), _rel(0.15, 0.0, 0.75 + 0.35 * u), float(shot.get("lens", 24.0)), float(shot.get("dutch", sgn * 6.5))
    if typ == "high_overview":
        d = dist or 7.2
        return _rel(-d * 0.52, sgn * d * 0.55, 6.2 - 1.0 * u_e), _rel(1.2, 0.0, -0.35), float(shot.get("lens", 26.0)), float(shot.get("dutch", 0.0))
    # orbit
    d = dist or 4.8
    a0 = math.radians(float(shot.get("az_start_deg", -42.0)))
    a1 = math.radians(float(shot.get("az_end_deg", 42.0)))
    az = a0 + (a1 - a0) * u
    return _rel(d * math.sin(az), sgn * d * math.cos(az), 0.75 + 0.28 * math.sin(u * math.pi)), _rel(0.0, 0.0, 0.38), float(shot.get("lens", 34.0)), float(shot.get("dutch", 2.0 * math.sin(u * math.pi)))


def build_custom_camera_cuts(
    scene,
    clip,
    cuts: Sequence[Dict[str, Any]],
    *,
    frame_end: int,
    name: str = "SceneCam",
):
    """Scene-agnostic camera cutter: the caller/AI chooses ANY world position, target, lens & roll per beat.

    Each entry in `cuts` specifies:
      {"f0": int, "f1": int, "pos": (N,3) array or callable(f_int)->xyz,
       "target": (N,3) array or callable(f_int)->xyz,
       "lens": float | array, "dutch": float | array (optional), "shake": array (optional)}.
    Automatically handles per-shot Euler unwrapping (zero ±180° flips) and `CONSTANT` hard-cut
    keys so cameras never smear across cuts regardless of world, genre, or framing style.
    """
    import bpy
    from mathutils import Quaternion, Vector

    from engine.animation.keypose_rig import unwrap_euler_deg
    from engine.core.motion_clip import bake, bake_euler_deg

    if not cuts:
        raise ValueError("cuts cannot be empty")
    cd = bpy.data.cameras.new(name)
    cd.sensor_width = 36.0
    cd.clip_start = 0.06
    cd.clip_end = 420.0
    cam = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(cam)
    scene.camera = cam

    idx0 = np.where((clip.f >= 1) & (clip.f <= frame_end))[0]
    frames = clip.f[idx0].astype(np.float64)
    n = len(frames)
    sh_n = np.random.default_rng(29).normal(0.0, 1.0, (clip.n, 3))

    def _eval_vec(spec, k_idx: int, gi: int, f_int: int) -> Vector:
        if callable(spec):
            return Vector(spec(f_int))
        arr = np.asarray(spec, dtype=np.float64)
        if arr.ndim == 1:
            return Vector(tuple(arr))
        return Vector(tuple(arr[gi if len(arr) == clip.n else min(k_idx, len(arr) - 1)]))

    def _eval_scalar(spec, k_idx: int, gi: int, default: float = 0.0) -> float:
        if spec is None:
            return default
        if np.ndim(spec) == 0:
            return float(spec)
        arr = np.asarray(spec, dtype=np.float64)
        return float(arr[gi if len(arr) == clip.n else min(k_idx, len(arr) - 1)])

    locs = np.zeros((n, 3))
    euls = np.zeros((n, 3))
    lenses = np.zeros(n)
    cut_frames: List[int] = []
    prev_cut = None
    seg_start = 0

    for k, gi in enumerate(idx0):
        f_int = int(round(clip.f[gi]))
        cur = next((c for c in cuts if int(c["f0"]) <= f_int <= int(c["f1"])), cuts[-1])
        if prev_cut is not None and cur is not prev_cut:
            euls[seg_start:k] = unwrap_euler_deg(euls[seg_start:k])
            seg_start = k
            cut_frames.append(k)
        prev_cut = cur

        p = _eval_vec(cur["pos"], k, gi, f_int)
        sh_mag = _eval_scalar(cur.get("shake"), k, gi, 0.0)
        if sh_mag > 0.0:
            p = p + Vector(tuple(sh_n[gi] * sh_mag))
        t = _eval_vec(cur["target"], k, gi, f_int)
        dutch = _eval_scalar(cur.get("dutch"), k, gi, 0.0)
        q = (t - p).to_track_quat("-Z", "Y") @ Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(dutch))
        locs[k] = tuple(p)
        euls[k] = tuple(math.degrees(a) for a in q.to_euler("XYZ"))
        lenses[k] = _eval_scalar(cur.get("lens"), k, gi, 35.0)

    euls[seg_start:] = unwrap_euler_deg(euls[seg_start:])
    bake(cam, "location", frames, locs)
    bake_euler_deg(cam, frames, euls[:, 0], euls[:, 1], euls[:, 2])
    bake(cd, "lens", frames, lenses)

    ad = cam.animation_data
    if cut_frames and ad and ad.action and hasattr(ad.action, "layers") and ad.action.layers:
        cb = ad.action.layers[0].strips[0].channelbag(ad.action_slot)
        cut_f_vals = {float(frames[c - 1]) for c in cut_frames if c > 0}
        for fc in cb.fcurves:
            for kp in fc.keyframe_points:
                if float(kp.co[0]) in cut_f_vals:
                    kp.interpolation = "CONSTANT"
            fc.update()
    return cam


def build_anime_shot_sequence(
    scene,
    clip,
    target_x: np.ndarray,
    target_y: np.ndarray,
    target_z: np.ndarray,
    yaw_deg: np.ndarray,
    shots: Sequence[Dict[str, Any]],
    *,
    frame_end: int,
    floor_zones: Sequence[Dict[str, float]] = (),
    shake: Optional[np.ndarray] = None,
    name: str = "AnimeDirectorCam",
):
    """Bake a multi-angle anime camera sequence across `[1..frame_end]` with hard cuts & smooth intra-shot motion."""
    import bpy
    from mathutils import Quaternion, Vector

    from engine.animation.keypose_rig import unwrap_euler_deg
    from engine.core.motion_clip import bake, bake_euler_deg

    errs = validate_shot_plan(shots, frame_end=frame_end)
    if errs:
        raise ValueError("; ".join(errs))

    cd = bpy.data.cameras.new(name)
    cd.sensor_width = 36.0
    cd.clip_start = 0.06
    cd.clip_end = 420.0
    cam = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(cam)
    scene.camera = cam

    idx0 = np.where((clip.f >= 1) & (clip.f <= frame_end))[0]
    frames = clip.f[idx0].astype(np.float64)
    n = len(frames)

    lag_x = clip.spring(target_x, hz=1.8, zeta=0.80)
    lag_y = clip.spring(target_y, hz=1.8, zeta=0.80)
    lag_z = clip.spring(target_z, hz=2.0, zeta=0.82)
    sh_n = np.random.default_rng(23).normal(0.0, 1.0, (clip.n, 3))

    locs = np.zeros((n, 3))
    euls = np.zeros((n, 3))
    lenses = np.zeros(n)

    def _find_shot(f_int: int) -> Dict[str, Any]:
        for sh in shots:
            if int(sh["f0"]) <= f_int <= int(sh["f1"]):
                return sh
        return shots[-1]

    # Bake shot-by-shot so Euler unwrapping never fights hard cuts!
    prev_sh = None
    seg_start = 0
    cut_frames: List[int] = []
    for k, gi in enumerate(idx0):
        f_int = int(round(clip.f[gi]))
        sh = _find_shot(f_int)
        if prev_sh is not None and sh is not prev_sh:
            euls[seg_start:k] = unwrap_euler_deg(euls[seg_start:k])
            seg_start = k
            cut_frames.append(k)
        prev_sh = sh

        dur = max(1.0, float(int(sh["f1"]) - int(sh["f0"])))
        u = (f_int - int(sh["f0"])) / dur
        use_lag = (sh["type"] in ("back_chase", "establishing_wide", "high_overview"))
        bx = float(lag_x[gi] if use_lag else target_x[gi])
        by = float(lag_y[gi] if use_lag else target_y[gi])
        bz = float(lag_z[gi] if use_lag else target_z[gi])
        cam_off, tgt_off, lens, dutch = compute_shot_offset(sh, u, math.radians(float(yaw_deg[gi])))

        cx, cy, cz = bx + cam_off[0], by + cam_off[1], bz + cam_off[2]
        for zbox in floor_zones:
            if zbox["x0"] <= cx <= zbox["x1"] and (zbox["y0"] - 0.5) <= cy <= (zbox["y1"] + 0.5):
                cz = max(cz, zbox["z"] + 0.55)
        cam_p = Vector((cx, cy, cz))
        if shake is not None:
            cam_p = cam_p + Vector(tuple(sh_n[gi] * float(shake[gi])))
        tgt_p = Vector((float(target_x[gi]) + tgt_off[0], float(target_y[gi]) + tgt_off[1], float(target_z[gi]) + tgt_off[2]))
        q = (tgt_p - cam_p).to_track_quat("-Z", "Y") @ Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(dutch))
        locs[k] = tuple(cam_p)
        euls[k] = tuple(math.degrees(a) for a in q.to_euler("XYZ"))
        lenses[k] = lens

    euls[seg_start:] = unwrap_euler_deg(euls[seg_start:])
    bake(cam, "location", frames, locs)
    bake_euler_deg(cam, frames, euls[:, 0], euls[:, 1], euls[:, 2])
    bake(cd, "lens", frames, lenses)

    # Set CONSTANT interpolation right on hard-cut boundary keys so cameras snap cleanly without smeared teleports!
    ad = cam.animation_data
    if cut_frames and ad and ad.action and hasattr(ad.action, "layers") and ad.action.layers:
        cb = ad.action.layers[0].strips[0].channelbag(ad.action_slot)
        cut_f_vals = {float(frames[c - 1]) for c in cut_frames if c > 0}
        for fc in cb.fcurves:
            for kp in fc.keyframe_points:
                if float(kp.co[0]) in cut_f_vals:
                    kp.interpolation = "CONSTANT"
            fc.update()
    return cam
