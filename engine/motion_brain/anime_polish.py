"""Anime/Sakuga Post-Synthesis Polish: Exact Stance Foot-Lock IK, Exaggeration, Self-Collision & VRM Baker."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np

from .bvh_fk import CIDX
from engine.motion_lang.physics import BoxSDF, smooth_curve_1d
from engine.motion_lang.skeleton import BodyDims, separate_leg_pair, solve_two_bone_ik, unit


def detect_foot_contacts(
    seq: np.ndarray,
    *,
    fps: float = 24.0,
    speed_thresh_mps: float = 0.42,
    height_thresh_m: float = 0.145,
) -> np.ndarray:
    """Return `(T, 2)` boolean ground-contact mask for `(foot_L, foot_R)`."""
    n = seq.shape[0]
    dt = 1.0 / fps
    contacts = np.zeros((n, 2), dtype=bool)
    for si, (fi, ti) in enumerate(((CIDX["foot_L"], CIDX["toe_L"]), (CIDX["foot_R"], CIDX["toe_R"]))):
        ank = seq[:, fi, :]
        toe = seq[:, ti, :]
        spd = np.zeros(n, dtype=np.float64)
        spd[1:] = np.linalg.norm(np.diff(ank[:, :2], axis=0), axis=-1) / dt
        spd[0] = spd[1] if n > 1 else 0.0
        min_z = np.minimum(ank[:, 2], toe[:, 2])
        raw = (spd < speed_thresh_mps) & (min_z < height_thresh_m)
        # Drop single-frame flicker contacts (< 2 consecutive frames)
        for t in range(1, n - 1):
            if raw[t] and not raw[t - 1] and not raw[t + 1]:
                raw[t] = False
        contacts[:, si] = raw
    return contacts


def lock_foot_contacts(
    seq: np.ndarray,
    *,
    fps: float = 24.0,
    dims: Optional[BodyDims] = None,
    sole_z: float = 0.095,
) -> Tuple[np.ndarray, np.ndarray]:
    """Kill foot-skating completely: pin stance foot XY dead-still & re-solve exact 2-bone analytical leg IK!"""
    out = seq.copy()
    contacts = detect_foot_contacts(out, fps=fps)
    n = out.shape[0]
    # Measure exact thigh/shin lengths per frame median (supports any performer height!)
    thigh_l = float(np.median(np.linalg.norm(out[:, CIDX["lower_leg_L"]] - out[:, CIDX["upper_leg_L"]], axis=-1)))
    shin_l = float(np.median(np.linalg.norm(out[:, CIDX["foot_L"]] - out[:, CIDX["lower_leg_L"]], axis=-1)))
    thigh_r = float(np.median(np.linalg.norm(out[:, CIDX["lower_leg_R"]] - out[:, CIDX["upper_leg_R"]], axis=-1)))
    shin_r = float(np.median(np.linalg.norm(out[:, CIDX["foot_R"]] - out[:, CIDX["lower_leg_R"]], axis=-1)))
    d = dims or BodyDims(thigh=thigh_l, shin=shin_l)

    for si, (hi, ki, fi, ti, tl, sl) in enumerate((
        (CIDX["upper_leg_L"], CIDX["lower_leg_L"], CIDX["foot_L"], CIDX["toe_L"], thigh_l, shin_l),
        (CIDX["upper_leg_R"], CIDX["lower_leg_R"], CIDX["foot_R"], CIDX["toe_R"], thigh_r, shin_r),
    )):
        t = 0
        while t < n:
            if not contacts[t, si]:
                t += 1
                continue
            t0 = t
            while t < n and contacts[t, si]:
                t += 1
            t1 = t
            # Pin stance ankle XY at median contact anchor & clamp Z neatly onto floor!
            anchor_xy = np.median(out[t0:t1, fi, :2], axis=0)
            toe_off = np.median(out[t0:t1, ti, :] - out[t0:t1, fi, :], axis=0)
            for k in range(t0, t1):
                # Smooth ease-in/out on first/last contact frame (zero pop!)
                blend = 1.0
                if t1 - t0 >= 4:
                    if k == t0 or k == t1 - 1:
                        blend = 0.72
                tgt = out[k, fi].copy()
                tgt[0] = (1.0 - blend) * tgt[0] + blend * anchor_xy[0]
                tgt[1] = (1.0 - blend) * tgt[1] + blend * anchor_xy[1]
                tgt[2] = min(tgt[2], sole_z + 0.015)
                tgt[2] = max(sole_z * 0.72, tgt[2])
                hip = out[k, hi]
                old_kn = out[k, ki]
                pole = old_kn
                kn, ank = solve_two_bone_ik(hip, tgt, tl, sl, pole, max_ext_ratio=0.992)
                # Anti-flip guard: never let 2-bone IK invert a knee backward onto the wrong side!
                mid = 0.5 * (hip + ank)
                if float(np.dot(kn - mid, old_kn - mid)) < 0.0 or float(np.linalg.norm(kn - old_kn)) > 0.22:
                    continue
                out[k, ki] = kn
                out[k, fi] = ank
                out[k, ti] = ank + toe_off
                if out[k, ti, 2] < 0.03:
                    out[k, ti, 2] = 0.03

    # Hard self-collision safety across every frame with anti-flip knee-pole guard!
    for k in range(n):
        lat = out[k, CIDX["upper_leg_L"]] - out[k, CIDX["upper_leg_R"]]
        hl, kl, fl = out[k, CIDX["upper_leg_L"]], out[k, CIDX["lower_leg_L"]], out[k, CIDX["foot_L"]]
        hr, kr, fr = out[k, CIDX["upper_leg_R"]], out[k, CIDX["lower_leg_R"]], out[k, CIDX["foot_R"]]
        nkl, nfl, nkr, nfr, fixed = separate_leg_pair(hl, kl, fl, hr, kr, fr, d, lateral_axis=lat, min_margin=0.018)
        if fixed:
            ckl, cfl = solve_two_bone_ik(hl, nfl, thigh_l, shin_l, kl)
            ckr, cfr = solve_two_bone_ik(hr, nfr, thigh_r, shin_r, kr)
            ml, mr = 0.5 * (hl + cfl), 0.5 * (hr + cfr)
            if float(np.dot(ckl - ml, kl - ml)) >= 0.0 and float(np.linalg.norm(ckl - kl)) <= 0.20:
                out[k, CIDX["lower_leg_L"]], out[k, CIDX["foot_L"]] = ckl, cfl
            if float(np.dot(ckr - mr, kr - mr)) >= 0.0 and float(np.linalg.norm(ckr - kr)) <= 0.20:
                out[k, CIDX["lower_leg_R"]], out[k, CIDX["foot_R"]] = ckr, cfr

    return out, contacts


def exaggerate_anime_motion(seq: np.ndarray, *, factor: float = 1.0) -> np.ndarray:
    """Disney Principle #10: Amplify athletic line-of-action, knee drive & arm swing cleanly!

    `factor = 1.0` preserves raw studio mocap 1:1; `1.15–1.30` gives crisp theatrical anime punch!
    """
    if abs(factor - 1.0) < 1e-3:
        return seq
    out = seq.copy()
    alpha = max(0.0, min(0.45, factor - 1.0))

    # Amplify limb swing directions relative to their hip/shoulder sockets (preserving exact bone lengths!)
    for root_k, mid_k, end_k in (
        ("upper_leg_L", "lower_leg_L", "foot_L"),
        ("upper_leg_R", "lower_leg_R", "foot_R"),
        ("upper_arm_L", "lower_arm_L", "hand_L"),
        ("upper_arm_R", "lower_arm_R", "hand_R"),
    ):
        ri, mi, ei = CIDX[root_k], CIDX[mid_k], CIDX[end_k]
        v1 = out[:, mi] - out[:, ri]
        v2 = out[:, ei] - out[:, mi]
        l1 = np.linalg.norm(v1, axis=-1, keepdims=True)
        l2 = np.linalg.norm(v2, axis=-1, keepdims=True)
        # Amplify deviations from mean resting limb vector while preserving exact per-frame bone length!
        m1 = np.mean(v1, axis=0, keepdims=True)
        m2 = np.mean(v2, axis=0, keepdims=True)
        nv1 = v1 + (v1 - m1) * alpha
        nv2 = v2 + (v2 - m2) * (alpha * 0.85)
        nv1 /= np.maximum(1e-6, np.linalg.norm(nv1, axis=-1, keepdims=True))
        nv2 /= np.maximum(1e-6, np.linalg.norm(nv2, axis=-1, keepdims=True))
        out[:, mi] = out[:, ri] + nv1 * l1
        out[:, ei] = out[:, mi] + nv2 * l2

    # Keep feet safely above floor plane after exaggeration
    min_z = np.minimum(out[:, CIDX["foot_L"], 2], out[:, CIDX["foot_R"], 2])
    floor_fix = np.maximum(0.0, 0.085 - min_z)
    out[:, :, 2] += floor_fix[:, None]
    return out


def apply_canonical_to_blender(
    character: dict,
    seq: np.ndarray,
    *,
    fps: float = 24.0,
    frame_start: int = 1,
    hand_preset: str = "fist",
    hand_timeline: Optional[Sequence[Tuple[int, str, str]]] = None,
    expression: Optional[Dict[str, float]] = None,
    step_twos: int = 0,
    bake_hair: bool = True,
) -> Dict[str, object]:
    """Bake any canonical `(T, 21, 3)` motion (`+X fwd, +Y left, +Z up`) onto ANY AMEA `.vrm` armature!

    Zero BVH round-trip bugs, zero `BasicInverseKinematics` corruption, zero IK constraint fights!
    """
    import bpy
    from mathutils import Matrix, Quaternion, Vector
    from engine.animation.secondary_motion import bake_springs
    from engine.char_forge.hand_pose import apply_hand_preset

    arm = character["armature"]
    bm = character["bone_map"]
    sc = bpy.context.scene
    sc.render.fps = int(round(fps))

    # Align VRM local forward (-Y) onto canonical +X!
    arm.rotation_mode = "XYZ"
    arm.rotation_euler = (0.0, 0.0, math.pi * 0.5)
    arm.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    # Disable IK constraints so canonical human studio motion plays cleanly 1-to-1
    for key in ("lower_arm_L", "lower_arm_R", "lower_leg_L", "lower_leg_R", "hand_L", "hand_R", "foot_L", "foot_R"):
        pb = arm.pose.bones.get(bm.get(key, ""))
        if pb:
            for c in pb.constraints:
                if c.type in ("IK", "COPY_ROTATION"):
                    c.influence = 0.0

    def _rw(k: str) -> Vector:
        return arm.matrix_world @ arm.data.bones[bm[k]].head_local

    # Scale root translation cleanly to target character's exact leg length!
    src_leg = float(np.median(np.linalg.norm(seq[:, CIDX["lower_leg_L"]] - seq[:, CIDX["upper_leg_L"]], axis=-1)
                              + np.linalg.norm(seq[:, CIDX["foot_L"]] - seq[:, CIDX["lower_leg_L"]], axis=-1)))
    dst_leg = (_rw("lower_leg_L") - _rw("upper_leg_L")).length + (_rw("foot_L") - _rw("lower_leg_L")).length
    hip_scale = (dst_leg / src_leg) if (src_leg > 1e-4 and dst_leg > 1e-4) else 1.0
    dst_hip_rest_z = _rw("hips").z
    src_hip_ref_z = float(np.percentile(seq[:, CIDX["hips"], 2], 50))
    # Anchor height relative to standing rest hip height so jumps soar & crouches drop accurately!
    src_stand_z = float(np.percentile(seq[:, CIDX["hips"], 2], 65))

    def _ortho_vrm(up_v: Vector, left_hint: Vector) -> Matrix:
        u = up_v.normalized()
        lh = left_hint - u * left_hint.dot(u)
        if lh.length < 1e-5:
            lh = Vector((0.0, 1.0, 0.0)) - u * u.y
        l_ax = lh.normalized()
        b_ax = u.cross(l_ax).normalized()
        m = Matrix.Identity(3)
        m[0][0], m[1][0], m[2][0] = l_ax.x, l_ax.y, l_ax.z
        m[0][1], m[1][1], m[2][1] = b_ax.x, b_ax.y, b_ax.z
        m[0][2], m[1][2], m[2][2] = u.x, u.y, u.z
        return m

    rest_frame = _ortho_vrm(Vector((0.0, 0.0, 1.0)), Vector((0.0, 1.0, 0.0)))
    child_dirs = {
        "upper_arm_L": (_rw("lower_arm_L") - _rw("upper_arm_L")).normalized(),
        "lower_arm_L": (_rw("hand_L") - _rw("lower_arm_L")).normalized(),
        "upper_arm_R": (_rw("lower_arm_R") - _rw("upper_arm_R")).normalized(),
        "lower_arm_R": (_rw("hand_R") - _rw("lower_arm_R")).normalized(),
        "upper_leg_L": (_rw("lower_leg_L") - _rw("upper_leg_L")).normalized(),
        "lower_leg_L": (_rw("foot_L") - _rw("lower_leg_L")).normalized(),
        "upper_leg_R": (_rw("lower_leg_R") - _rw("upper_leg_R")).normalized(),
        "lower_leg_R": (_rw("foot_R") - _rw("lower_leg_R")).normalized(),
    }

    if arm.animation_data is None:
        arm.animation_data_create()
    act = bpy.data.actions.new(f"{arm.name}_BrainV5")
    arm.animation_data.action = act

    for k in ("hips", "spine", "chest", "neck", "head", "upper_arm_L", "lower_arm_L", "hand_L", "upper_arm_R", "lower_arm_R", "hand_R", "upper_leg_L", "lower_leg_L", "foot_L", "upper_leg_R", "lower_leg_R", "foot_R"):
        arm.pose.bones[bm[k]].rotation_mode = "QUATERNION"

    q_prev: Dict[str, Quaternion] = {}

    def _swing(pb, want_dir: Vector, key: str) -> None:
        p_rot = (arm.matrix_world.to_3x3() @ pb.parent.matrix.to_3x3()).normalized() if pb.parent else arm.matrix_world.to_3x3().normalized()
        p_rst = (arm.matrix_world.to_3x3() @ pb.parent.bone.matrix_local.to_3x3()).normalized() if pb.parent else arm.matrix_world.to_3x3().normalized()
        b_rst = (arm.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
        base_d = (p_rot @ p_rst.transposed() @ child_dirs[key]).normalized()
        q_sw = base_d.rotation_difference(want_dir.normalized())
        r_w = q_sw.to_matrix() @ p_rot @ p_rst.transposed() @ b_rst
        m = r_w.to_4x4()
        m.translation = arm.matrix_world @ pb.matrix.translation
        pb.matrix = arm.matrix_world.inverted() @ m
        bpy.context.view_layer.update()
        if key in q_prev and pb.rotation_quaternion.dot(q_prev[key]) < 0.0:
            pb.rotation_quaternion.negate()
        q_prev[key] = pb.rotation_quaternion.copy()

    def _set_frame(pb, rm: Matrix, key: str) -> None:
        b_rst = (arm.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
        r_w = rm @ rest_frame.transposed() @ b_rst
        m = r_w.to_4x4()
        m.translation = arm.matrix_world @ pb.matrix.translation
        pb.matrix = arm.matrix_world.inverted() @ m
        bpy.context.view_layer.update()
        if key in q_prev and pb.rotation_quaternion.dot(q_prev[key]) < 0.0:
            pb.rotation_quaternion.negate()
        q_prev[key] = pb.rotation_quaternion.copy()

    f0 = int(frame_start)
    n = seq.shape[0]
    f1 = f0 + n - 1

    # Measure vertical offset so absolute floor height aligns accurately (using rest sole height ~0.095)
    min_foot_z = float(np.percentile(np.minimum(seq[:, CIDX["toe_L"], 2], seq[:, CIDX["toe_R"], 2]), 2.0))

    for i in range(n):
        fr = f0 + i
        J = [Vector((float(seq[i, k, 0]), float(seq[i, k, 1]), float(seq[i, k, 2]))) for k in range(21)]

        hip_l = J[CIDX["upper_leg_L"]] - J[CIDX["upper_leg_R"]]
        sh_l = J[CIDX["upper_arm_L"]] - J[CIDX["upper_arm_R"]]
        r_hip = _ortho_vrm(J[CIDX["spine"]] - J[CIDX["hips"]], hip_l)
        r_spn = _ortho_vrm(J[CIDX["chest"]] - J[CIDX["spine"]], hip_l.lerp(sh_l, 0.5))
        r_chs = _ortho_vrm(J[CIDX["neck"]] - J[CIDX["chest"]], sh_l)
        q_ch = r_chs.to_quaternion()
        q_hd = _ortho_vrm(J[CIDX["head"]] - J[CIDX["neck"]], sh_l).to_quaternion()
        r_hd = q_ch.slerp(q_hd, 0.35).to_matrix()

        pb_hip = arm.pose.bones[bm["hips"]]
        b_rst = (arm.matrix_world.to_3x3() @ pb_hip.bone.matrix_local.to_3x3()).normalized()
        m_hip = (r_hip @ rest_frame.transposed() @ b_rst).to_4x4()
        m_hip.translation = Vector((
            J[CIDX["hips"]].x * hip_scale,
            J[CIDX["hips"]].y * hip_scale,
            dst_hip_rest_z + (J[CIDX["hips"]].z - src_stand_z) * hip_scale,
        ))
        pb_hip.matrix = arm.matrix_world.inverted() @ m_hip
        bpy.context.view_layer.update()
        if "hips" in q_prev and pb_hip.rotation_quaternion.dot(q_prev["hips"]) < 0.0:
            pb_hip.rotation_quaternion.negate()
        q_prev["hips"] = pb_hip.rotation_quaternion.copy()
        pb_hip.keyframe_insert("location", frame=fr)
        pb_hip.keyframe_insert("rotation_quaternion", frame=fr)

        for k, rm in (("spine", r_spn), ("chest", r_chs), ("neck", r_chs), ("head", r_hd)):
            pb = arm.pose.bones[bm[k]]
            _set_frame(pb, rm, k)
            pb.keyframe_insert("rotation_quaternion", frame=fr)

        for k, a, b in (
            ("upper_leg_L", "upper_leg_L", "lower_leg_L"),
            ("lower_leg_L", "lower_leg_L", "foot_L"),
            ("upper_leg_R", "upper_leg_R", "lower_leg_R"),
            ("lower_leg_R", "lower_leg_R", "foot_R"),
            ("upper_arm_L", "upper_arm_L", "lower_arm_L"),
            ("lower_arm_L", "lower_arm_L", "hand_L"),
            ("upper_arm_R", "upper_arm_R", "lower_arm_R"),
            ("lower_arm_R", "lower_arm_R", "hand_R"),
        ):
            vec = J[CIDX[b]] - J[CIDX[a]]
            if vec.length < 1e-4:
                continue
            pb = arm.pose.bones[bm[k]]
            _swing(pb, vec, k)
            pb.keyframe_insert("rotation_quaternion", frame=fr)

        for side in ("L", "R"):
            fv = J[CIDX["toe_" + side]] - J[CIDX["foot_" + side]]
            if fv.length > 0.02:
                pb_f = arm.pose.bones[bm["foot_" + side]]
                p_rot = (arm.matrix_world.to_3x3() @ pb_f.parent.matrix.to_3x3()).normalized()
                p_rst = (arm.matrix_world.to_3x3() @ pb_f.parent.bone.matrix_local.to_3x3()).normalized()
                b_f_rst = (arm.matrix_world.to_3x3() @ pb_f.bone.matrix_local.to_3x3()).normalized()
                base_d = (p_rot @ p_rst.transposed() @ Vector((0.92, 0.0, -0.39)).normalized()).normalized()
                q_sw = base_d.rotation_difference(fv.normalized())
                m_f = (q_sw.to_matrix() @ p_rot @ p_rst.transposed() @ b_f_rst).to_4x4()
                m_f.translation = arm.matrix_world @ pb_f.matrix.translation
                pb_f.matrix = arm.matrix_world.inverted() @ m_f
                bpy.context.view_layer.update()
                pb_f.keyframe_insert("rotation_quaternion", frame=fr)
            pb_h = arm.pose.bones[bm["hand_" + side]]
            pb_h.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
            pb_h.keyframe_insert("rotation_quaternion", frame=fr)

    # Single clean mesh grounding offset so soles kiss Z=0 with zero floating/sinking!
    if character.get("meshes"):
        min_z = 999.0
        dg = bpy.context.evaluated_depsgraph_get()
        body_m = next((m for m in character["meshes"] if "body" in m.name.lower()), character["meshes"][0])
        for f in range(f0, f1 + 1, max(1, (f1 - f0) // 24)):
            sc.frame_set(f)
            me_ev = body_m.evaluated_get(dg).to_mesh()
            if me_ev.vertices:
                min_z = min(min_z, min((body_m.matrix_world @ v.co).z for v in me_ev.vertices))
            body_m.evaluated_get(dg).to_mesh_clear()
        if min_z < 900.0 and abs(min_z) > 1e-3:
            arm.location.z -= min_z

    if hand_timeline:
        for pf, hl, hr in hand_timeline:
            apply_hand_preset(arm, "L", hl, frame=pf)
            apply_hand_preset(arm, "R", hr, frame=pf)
    else:
        for side in ("L", "R"):
            apply_hand_preset(arm, side, hand_preset, frame=f0)

    face = next((o for o in character.get("meshes", []) if "face" in o.name.lower()), None)
    if face is not None and face.data.shape_keys:
        kb = face.data.shape_keys.key_blocks
        for nm, val in (expression or {"Face_Blendshape.Fcl_BRW_Angry": 0.55, "Face_Blendshape.Fcl_EYE_Angry": 0.25}).items():
            k = kb.get(nm)
            if k:
                k.value = float(val)
                k.keyframe_insert("value", frame=f0)
        blink_k = kb.get("Face_Blendshape.Fcl_EYE_Close")
        if blink_k:
            for bf in range(f0 + 26, f1 - 6, 60):
                for df, v in ((-1, 0.0), (0, 1.0), (2, 1.0), (4, 0.0)):
                    blink_k.value = v
                    blink_k.keyframe_insert("value", frame=bf + df)

    sp_count = bake_springs(arm, f0, f1) if bake_hair else 0
    if step_twos >= 2:
        from engine.camera.timing_curves import set_character_stepped_timing
        set_character_stepped_timing(arm, on_frames=step_twos)

    sc.frame_start = f0
    sc.frame_end = f1
    sc.frame_set(f0)
    return {"frame_range": [f0, f1], "spring_bones": sp_count, "hip_scale": round(hip_scale, 4)}
