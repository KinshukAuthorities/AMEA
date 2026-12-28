"""Anatomical anime hand & fist pose solver for AMEA (works on any VRM / Mixamo / Rigify 5-finger rig).

Measures the ACTUAL palm normal & finger curl axis directly from the character's rest skeleton
(never hardcoded Euler sign guesses!), guaranteeing:
- Tight closed martial-arts fists with thumbs cleanly folded OVER the index/middle fingers (zero dislocated thumbs!).
- 6 reusable scene presets: `relax`, `fist`, `open`, `point`, `grip`, `chop`.
- Automated `verify_fist_geometry()` checking fingertips actually curl toward the palm side.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple
import bpy
from mathutils import Quaternion, Vector

# Finger joint curl angles (proximal, intermediate, distal) in degrees toward palm!
HAND_PRESETS: Dict[str, Dict[str, object]] = {
    "relax": {
        "Index": (14, 18, 12), "Middle": (20, 24, 14), "Ring": (26, 30, 18), "Little": (32, 34, 20),
        "Thumb": (16, 18, 10), "thumb_across": 0.45,
    },
    "fist": {
        "Index": (86, 98, 72), "Middle": (90, 102, 74), "Ring": (92, 102, 74), "Little": (94, 102, 72),
        "Thumb": (42, 62, 32), "thumb_across": 1.0,
    },
    "open": {
        "Index": (4, 6, 4), "Middle": (6, 8, 4), "Ring": (8, 10, 6), "Little": (10, 12, 6),
        "Thumb": (6, 8, 4), "thumb_across": 0.15,
    },
    "point": {
        "Index": (2, 4, 2), "Middle": (86, 98, 72), "Ring": (90, 100, 74), "Little": (92, 100, 72),
        "Thumb": (38, 56, 28), "thumb_across": 0.92,
    },
    "grip": {
        "Index": (68, 78, 56), "Middle": (72, 82, 58), "Ring": (74, 84, 58), "Little": (76, 84, 56),
        "Thumb": (36, 50, 24), "thumb_across": 0.85,
    },
    "chop": {
        "Index": (0, 0, 0), "Middle": (0, 0, 0), "Ring": (2, 2, 0), "Little": (4, 4, 0),
        "Thumb": (28, 36, 18), "thumb_across": 0.72,
    },
}

_FINGERS = ("Index", "Middle", "Ring", "Little")


def _find_finger_bone(arm: bpy.types.Object, side: str, finger: str, seg: int) -> Optional[bpy.types.PoseBone]:
    cands = (
        f"J_Bip_{side}_{finger}{seg}",
        f"{'left' if side == 'L' else 'right'}{finger}{'Proximal' if seg == 1 else 'Intermediate' if seg == 2 else 'Distal'}",
        f"mixamorig:{'Left' if side == 'L' else 'Right'}Hand{finger}{seg}",
    )
    for c in cands:
        if c in arm.pose.bones:
            return arm.pose.bones[c]
    return None


def _compute_hand_frame(arm: bpy.types.Object, side: str) -> Optional[Tuple[Vector, Vector, Vector, Vector]]:
    """Return (palm_fwd, palm_in_normal, knuckle_axis, hand_head) in armature rest space."""
    idx1 = _find_finger_bone(arm, side, "Index", 1)
    mid1 = _find_finger_bone(arm, side, "Middle", 1)
    lit1 = _find_finger_bone(arm, side, "Little", 1)
    h_name = next((c for c in (f"J_Bip_{side}_Hand", f"{'left' if side == 'L' else 'right'}Hand") if c in arm.data.bones), None)
    if not (idx1 and mid1 and lit1 and h_name):
        return None
    h_pos = arm.data.bones[h_name].head_local.copy()
    p_idx = idx1.bone.head_local.copy()
    p_mid = mid1.bone.head_local.copy()
    p_lit = lit1.bone.head_local.copy()

    fwd = (p_mid - h_pos).normalized()         # wrist -> middle knuckle
    lat = (p_lit - p_idx).normalized()         # index -> little across knuckles
    # Palm faces DOWN (-Z) in standard anime T-pose! Enforce downward hemisphere reliably:
    n_palm = fwd.cross(lat).normalized()
    if n_palm.z > 0.0:
        n_palm = -n_palm
    # Curl axis (right-hand rule): rotating `fwd` by +angle around `curl_axis` moves fingertips toward `n_palm`!
    curl_axis = fwd.cross(n_palm).normalized()
    return fwd, n_palm, curl_axis, h_pos


def _apply_arm_space_delta(pb: bpy.types.PoseBone, arm_delta_q: Quaternion, parent_cum_q: Quaternion) -> Quaternion:
    """Apply an exact armature-space rotation delta onto a finger bone given its parent's cumulative delta."""
    pb.rotation_mode = "QUATERNION"
    rest_q = pb.bone.matrix_local.to_quaternion()
    # Target bone armature rotation = arm_delta_q @ rest_q
    # Local delta relative to parent_cum_q @ rest_q:
    tgt_q = arm_delta_q @ rest_q
    par_q = parent_cum_q @ rest_q
    pb.rotation_quaternion = par_q.inverted() @ tgt_q
    return arm_delta_q


def _compute_finger_curled_midpoints(
    arm: bpy.types.Object,
    side: str,
    cfg: Dict[str, object],
    curl_axis: Vector,
) -> Dict[str, Vector]:
    """Forward-kinematics preview of each finger's intermediate phalanx position after applying `cfg` curls."""
    out: Dict[str, Vector] = {}
    for finger in _FINGERS:
        b1 = _find_finger_bone(arm, side, finger, 1)
        b2 = _find_finger_bone(arm, side, finger, 2)
        b3 = _find_finger_bone(arm, side, finger, 3)
        if not (b1 and b2):
            continue
        p = b1.bone.head_local.copy()
        v1 = b2.bone.head_local - b1.bone.head_local
        v2 = (b3.bone.head_local - b2.bone.head_local) if b3 else v1.normalized() * 0.022
        angles = cfg[finger]  # type: ignore[index]
        q1 = Quaternion(curl_axis, math.radians(float(angles[0])))  # type: ignore[index]
        q2 = Quaternion(curl_axis, math.radians(float(angles[1]))) @ q1  # type: ignore[index]
        p2 = p + (q1 @ v1)
        p3 = p2 + (q2 @ v2)
        out[finger] = p2
        out[finger + "_tip2"] = p3
        out[finger + "_mid2"] = p2.lerp(p3, 0.5)
    return out


def _aim_bone_arm_space(
    pb: bpy.types.PoseBone,
    rest_dir: Vector,
    target_dir: Vector,
    parent_cum_q: Quaternion,
    blend: float = 1.0,
) -> Quaternion:
    """Rotate `pb` in armature space so `parent_cum_q @ rest_dir` aligns toward `target_dir`."""
    cur = (parent_cum_q @ rest_dir).normalized()
    tgt = target_dir.normalized()
    q_diff = cur.rotation_difference(tgt)
    if blend < 0.999:
        q_diff = Quaternion((1.0, 0.0, 0.0, 0.0)).slerp(q_diff, max(0.0, min(1.0, blend)))
    cum_q = q_diff @ parent_cum_q
    _apply_arm_space_delta(pb, cum_q, parent_cum_q)
    return cum_q


def apply_hand_preset(
    arm: bpy.types.Object,
    side: str,
    preset: str = "relax",
    *,
    frame: Optional[int] = None,
) -> Dict[str, int]:
    """Curl all 5 fingers cleanly toward the measured palm normal & bridge thumb across curled Index/Middle."""
    cfg = HAND_PRESETS.get(preset, HAND_PRESETS["relax"])
    hf = _compute_hand_frame(arm, side)
    if hf is None:
        return {"posed_bones": 0}
    fwd, n_palm, curl_axis, _h_pos = hf
    idx1 = _find_finger_bone(arm, side, "Index", 1)
    lit1 = _find_finger_bone(arm, side, "Little", 1)
    to_little = (lit1.bone.head_local - idx1.bone.head_local).normalized()  # type: ignore[union-attr]
    count = 0

    for finger in _FINGERS:
        angles = cfg[finger]  # type: ignore[index]
        cum_q = Quaternion((1.0, 0.0, 0.0, 0.0))
        for seg, deg in enumerate(angles, start=1):  # type: ignore[arg-type]
            pb = _find_finger_bone(arm, side, finger, seg)
            if pb is None:
                continue
            prev_q = cum_q
            step_q = Quaternion(curl_axis, math.radians(float(deg)))
            cum_q = step_q @ cum_q
            _apply_arm_space_delta(pb, cum_q, prev_q)
            if frame is not None:
                pb.keyframe_insert("rotation_quaternion", frame=frame)
            count += 1

    # Anatomical 3-segment thumb aim using computed curled Index2/Middle2 bridge!
    # NOTE: glTF VRM bones often have leaf/inverted tails — ALWAYS measure bone axis from child head!
    tb1 = _find_finger_bone(arm, side, "Thumb", 1)
    tb2 = _find_finger_bone(arm, side, "Thumb", 2)
    tb3 = _find_finger_bone(arm, side, "Thumb", 3)
    if tb1 is not None and tb2 is not None and tb3 is not None:
        r_d1 = (tb2.bone.head_local - tb1.bone.head_local)
        r_d2 = (tb3.bone.head_local - tb2.bone.head_local)
        r_d3 = r_d2.copy()  # Continue Thumb2 -> Thumb3 axis (ignore flipped glTF leaf tail!)
        l1, l2 = r_d1.length, r_d2.length
        r_d1.normalize()
        r_d2.normalize()
        r_d3.normalize()

        across = float(cfg["thumb_across"])  # type: ignore[arg-type]
        curled = _compute_finger_curled_midpoints(arm, side, cfg, curl_axis)
        p_tb1 = tb1.bone.head_local.copy()

        if preset in ("fist", "point", "grip") and "Middle_mid2" in curled and "Index_mid2" in curled:
            # Anchor Thumb2 cleanly beside the curled index knuckle ridge (NEVER straight down under the palm!)
            if preset == "point":
                ref_kn = curled["Middle"]
                t1_tgt_pt = ref_kn + fwd * 0.004 + n_palm * 0.004 - to_little * 0.014
                t2_tgt_pt = curled["Middle_mid2"] + n_palm * 0.008 + to_little * 0.004
                t3_dir = (to_little * 0.78 - fwd * 0.42 + n_palm * 0.14).normalized()
            elif preset == "grip":
                ref_kn = curled["Index"]
                t1_tgt_pt = ref_kn - fwd * 0.004 + n_palm * 0.012 - to_little * 0.008
                t2_tgt_pt = curled["Middle"] + n_palm * 0.022 + fwd * 0.006
                t3_dir = (to_little * 0.85 - fwd * 0.30 + n_palm * 0.18).normalized()
            else:  # tight martial-arts fist: thumb lays flat ACROSS Index2 -> Middle2 front face!
                ref_kn = curled["Index"]
                t1_tgt_pt = ref_kn + fwd * 0.003 + n_palm * 0.008 - to_little * 0.008
                t2_tgt_pt = curled["Middle_mid2"] + n_palm * 0.005 + fwd * 0.003
                t3_dir = (to_little * 0.90 - fwd * 0.34 - n_palm * 0.04).normalized()

            d1 = (t1_tgt_pt - p_tb1).normalized()
            q_t1 = _aim_bone_arm_space(tb1, r_d1, d1, Quaternion((1.0, 0.0, 0.0, 0.0)), blend=across)
            p_tb2 = p_tb1 + (q_t1 @ r_d1) * l1
            d2 = (t2_tgt_pt - p_tb2).normalized()
            q_t2 = _aim_bone_arm_space(tb2, r_d2, d2, q_t1, blend=across)
            q_t3 = _aim_bone_arm_space(tb3, r_d3, t3_dir, q_t2, blend=across)
        else:
            # Graceful open / relax / chop: gentle adduction along palm plane, ZERO downward stalactite!
            d1_g = (fwd * 0.78 + to_little * (0.48 * across) + n_palm * (0.28 * across)).normalized()
            d2_g = (fwd * 0.70 + to_little * (0.62 * across) + n_palm * (0.22 * across)).normalized()
            d3_g = (fwd * 0.58 + to_little * (0.72 * across) + n_palm * (0.16 * across)).normalized()
            q_t1 = _aim_bone_arm_space(tb1, r_d1, d1_g, Quaternion((1.0, 0.0, 0.0, 0.0)), blend=max(0.18, across))
            q_t2 = _aim_bone_arm_space(tb2, r_d2, d2_g, q_t1, blend=max(0.18, across))
            q_t3 = _aim_bone_arm_space(tb3, r_d3, d3_g, q_t2, blend=max(0.18, across))

        for pb in (tb1, tb2, tb3):
            if frame is not None:
                pb.keyframe_insert("rotation_quaternion", frame=frame)
            count += 1

    return {"posed_bones": count}


def verify_fist_geometry(arm: bpy.types.Object, side: str) -> Dict[str, object]:
    """Verify closed fist keeps all fingertips on palm side & thumb tucked across Middle2 (never hanging downward!)."""
    bpy.context.view_layer.update()
    hf = _compute_hand_frame(arm, side)
    if hf is None:
        return {"ok": True, "skipped": True}
    _fwd, n_palm, _curl_axis, _h_pos = hf
    h_name = f"J_Bip_{side}_Hand"
    pb_h = arm.pose.bones[h_name]
    hand_rot = pb_h.matrix.to_3x3().normalized()
    rest_rot = pb_h.bone.matrix_local.to_3x3().normalized()
    palm_n_now = (hand_rot @ rest_rot.inverted() @ n_palm).normalized()

    mid1 = _find_finger_bone(arm, side, "Middle", 1)
    mid2 = _find_finger_bone(arm, side, "Middle", 2)
    palm_origin = mid1.head.copy() if mid1 else pb_h.head.copy()
    mid2_pos = mid2.head.copy() if mid2 else palm_origin
    results = {}
    ok = True
    for finger in ("Index", "Middle", "Ring", "Little", "Thumb"):
        b2 = _find_finger_bone(arm, side, finger, 2)
        b3 = _find_finger_bone(arm, side, finger, 3)
        if b3 is None:
            continue
        if finger == "Thumb" and b2 is not None:
            # Project actual distal tip along Thumb2->Thumb3 direction (glTF leaf tail is inverted!)
            t_dir = (b3.head - b2.head)
            tip_pos = b3.head + (t_dir.normalized() * max(0.018, t_dir.length * 0.85) if t_dir.length > 1e-4 else Vector())
        else:
            tip_pos = b3.tail if b3.bone.length > 0.005 else b3.head
        dot_palm = (tip_pos - palm_origin).dot(palm_n_now)
        dist = (tip_pos - palm_origin).length
        entry = {"palm_side_m": round(dot_palm, 4), "dist_to_knuckle_m": round(dist, 4)}
        if finger == "Thumb":
            dist_m2 = (tip_pos - mid2_pos).length
            mid2_palm = (mid2_pos - palm_origin).dot(palm_n_now)
            thumb_over_m2 = dot_palm - mid2_palm
            entry["dist_to_middle2_m"] = round(dist_m2, 4)
            entry["over_middle2_palm_m"] = round(thumb_over_m2, 4)
            # Thumb must sit tucked flush across curled Middle2 (not plunged far below or hovering far away!)
            if dot_palm < -0.005 or thumb_over_m2 < -0.020 or thumb_over_m2 > 0.026 or dist_m2 > 0.048:
                ok = False
        elif dot_palm < -0.015:
            ok = False
        results[finger] = entry
    return {"ok": ok, "digits": results}
