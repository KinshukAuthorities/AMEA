"""Direct 3D-joint retargeting + anime polish bridge for MoMask `.npy` / `.bvh` outputs.

KEY DESIGN (eliminates ALL BVH `BasicInverseKinematics` & `template.bvh` hunchback/twist corruption!):
- Retargets MoMask's TRUE raw `(T, 22, 3)` HumanML3D 3D joint positions directly onto AMEA's `.vrm`
  skeleton using orthonormal torso frames (hips, spine, chest, neck, head) + exact smallest-arc
  limb vector alignment (arms, legs, feet) — ZERO intermediate BVH IK approximation!
- Resamples smoothly from 20 fps -> scene FPS (24 fps).
- Keeps `.bvh` fallback (`apply_t2m_bvh_to_character`) for external mocap files.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, Optional
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from engine.assets.mocap_retarget import retarget_bvh_to_character
from engine.animation.secondary_motion import bake_springs
from engine.char_forge.hand_pose import apply_hand_preset


def _orthonormal_frame(up: Vector, left_hint: Vector) -> Matrix:
    """Build 3x3 world rotation matrix whose columns are (left, back, up) = VRM (+X, +Y, +Z)."""
    u = up.normalized()
    lh = left_hint - u * left_hint.dot(u)
    if lh.length < 1e-5:
        lh = Vector((1.0, 0.0, 0.0))
        lh = lh - u * lh.dot(u)
    l_ax = lh.normalized()
    b_ax = u.cross(l_ax).normalized()  # up × left = +Y (back in Blender VRM!)
    m = Matrix.Identity(3)
    m[0][0], m[1][0], m[2][0] = l_ax.x, l_ax.y, l_ax.z
    m[0][1], m[1][1], m[2][1] = b_ax.x, b_ax.y, b_ax.z
    m[0][2], m[1][2], m[2][2] = u.x, u.y, u.z
    return m


def _swing_to_dir(pb: bpy.types.PoseBone, arm: bpy.types.Object, child_rest_vec_w: Vector, want_dir_w: Vector, q_prev: Dict[str, Quaternion], key_name: str) -> None:
    """Rotate `pb` around its live head so its rest child direction aligns cleanly onto `want_dir_w`."""
    parent_rot_w = (arm.matrix_world.to_3x3() @ pb.parent.matrix.to_3x3()).normalized() if pb.parent else arm.matrix_world.to_3x3().normalized()
    p_rest_w = (arm.matrix_world.to_3x3() @ pb.parent.bone.matrix_local.to_3x3()).normalized() if pb.parent else arm.matrix_world.to_3x3().normalized()
    # Direction the limb points if pb has identity local rotation right now
    b_rest_w = (arm.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
    base_dir_w = (parent_rot_w @ p_rest_w.transposed() @ child_rest_vec_w).normalized()
    q_swing = base_dir_w.rotation_difference(want_dir_w.normalized())
    r_tgt_w = q_swing.to_matrix() @ parent_rot_w @ p_rest_w.transposed() @ b_rest_w
    m_tgt = r_tgt_w.to_4x4()
    m_tgt.translation = arm.matrix_world @ pb.matrix.translation
    pb.matrix = arm.matrix_world.inverted() @ m_tgt
    bpy.context.view_layer.update()
    if key_name in q_prev and pb.rotation_quaternion.dot(q_prev[key_name]) < 0.0:
        pb.rotation_quaternion.negate()
    q_prev[key_name] = pb.rotation_quaternion.copy()


def _apply_frame_rot(pb: bpy.types.PoseBone, arm: bpy.types.Object, r_tgt_w: Matrix, rest_frame_w: Matrix, q_prev: Dict[str, Quaternion], key_name: str) -> None:
    """Rotate `pb` so its anatomical world frame matches `r_tgt_w` (ZERO hunchback/barrel-chest offset!)."""
    b_rest_w = (arm.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
    r_bone_w = r_tgt_w @ rest_frame_w.transposed() @ b_rest_w
    m_tgt = r_bone_w.to_4x4()
    m_tgt.translation = arm.matrix_world @ pb.matrix.translation
    pb.matrix = arm.matrix_world.inverted() @ m_tgt
    bpy.context.view_layer.update()
    if key_name in q_prev and pb.rotation_quaternion.dot(q_prev[key_name]) < 0.0:
        pb.rotation_quaternion.negate()
    q_prev[key_name] = pb.rotation_quaternion.copy()


def analyze_trajectory(character: dict, f_start: int, f_end: int) -> Dict[str, object]:
    """Measure live evaluated hips & foot world coordinates across `[f_start, f_end]`."""
    sc = bpy.context.scene
    arm = character["armature"]
    bm = character["bone_map"]
    samples = []
    for f in range(f_start, f_end + 1):
        sc.frame_set(f)
        bpy.context.view_layer.update()
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        hd = arm.matrix_world @ arm.pose.bones[bm["head"]].head
        fl = arm.matrix_world @ arm.pose.bones[bm["foot_L"]].head
        fr = arm.matrix_world @ arm.pose.bones[bm["foot_R"]].head
        samples.append((f, hp.copy(), hd.copy(), fl.copy(), fr.copy()))

    slide_pt = min(samples, key=lambda s: s[1].z)
    jump_pt = max(samples, key=lambda s: s[1].z)
    return {
        "frame_start": f_start,
        "frame_end": f_end,
        "start_hip": [round(x, 3) for x in samples[0][1]],
        "end_hip": [round(x, 3) for x in samples[-1][1]],
        "lowest_hip": {
            "frame": slide_pt[0],
            "hip": [round(x, 3) for x in slide_pt[1]],
            "head_z": round(slide_pt[2].z, 3),
        },
        "highest_hip": {
            "frame": jump_pt[0],
            "hip": [round(x, 3) for x in jump_pt[1]],
            "min_foot_z": round(min(jump_pt[3].z, jump_pt[4].z), 3),
        },
        "min_foot_z_all": round(min(min(s[3].z, s[4].z) for s in samples), 4),
    }


def apply_t2m_joints_to_character(
    npy_path: str | Path,
    character: dict,
    *,
    src_fps: float = 20.0,
    dst_fps: float = 24.0,
    frame_start: int = 1,
    hand_preset: str = "fist",
    expression: Optional[Dict[str, float]] = None,
    step_twos: int = 0,
    bake_hair_springs: bool = True,
    ground_feet: bool = True,
) -> Dict[str, object]:
    """Retarget RAW HumanML3D `(T, 22, 3)` joint coords directly onto AMEA `.vrm` with zero BVH IK corruption."""
    raw = np.load(str(npy_path)).astype(np.float64)
    if raw.ndim != 3 or raw.shape[1:] != (22, 3):
        raise ValueError(f"Expected (T, 22, 3) joints array, got {raw.shape}")

    # Convert HumanML3D (X=left, Y=up, Z=fwd) -> Blender VRM world (X=left, Y=-Z=back, Z=Y=up)
    pts = np.empty_like(raw)
    pts[..., 0] = raw[..., 0]
    pts[..., 1] = -raw[..., 2]
    pts[..., 2] = raw[..., 1]

    # Resample smoothly from 20 fps -> dst_fps (24 fps)
    t_src = np.arange(pts.shape[0], dtype=np.float64) / src_fps
    duration = t_src[-1]
    n_dst = max(2, int(round(duration * dst_fps)) + 1)
    t_dst = np.linspace(0.0, duration, n_dst)
    seq = np.empty((n_dst, 22, 3), dtype=np.float64)
    for j_i in range(22):
        for c_i in range(3):
            seq[:, j_i, c_i] = np.interp(t_dst, t_src, pts[:, j_i, c_i])

    # Center starting XY cleanly at origin
    seq[..., 0] -= seq[0, 0, 0]
    seq[..., 1] -= seq[0, 0, 1]

    arm = character["armature"]
    bm = character["bone_map"]
    sc = bpy.context.scene
    sc.render.fps = int(dst_fps)

    # Disable any IK constraints so raw human motion transfers faithfully with zero fights!
    for key in ("lower_arm_L", "lower_arm_R", "lower_leg_L", "lower_leg_R", "hand_L", "hand_R", "foot_L", "foot_R"):
        pb = arm.pose.bones.get(bm.get(key, ""))
        if pb:
            for c in pb.constraints:
                if c.type in ("IK", "COPY_ROTATION"):
                    c.influence = 0.0

    # Measure leg-length ratio so pelvis height & travel match target character proportions!
    def _rest_w(key: str) -> Vector:
        return arm.matrix_world @ arm.data.bones[bm[key]].head_local

    s_leg = float(np.linalg.norm(seq[0, 4] - seq[0, 1]) + np.linalg.norm(seq[0, 7] - seq[0, 4]))
    d_leg = (_rest_w("lower_leg_L") - _rest_w("upper_leg_L")).length + (_rest_w("foot_L") - _rest_w("lower_leg_L")).length
    hip_scale = (d_leg / s_leg) if (s_leg > 1e-4 and d_leg > 1e-4) else 1.0
    dst_hip_rest_z = _rest_w("hips").z
    src_hip0_z = float(seq[0, 0, 2])

    # Rest limb directions in Blender world space
    child_dirs: Dict[str, Vector] = {
        "upper_arm_L": (_rest_w("lower_arm_L") - _rest_w("upper_arm_L")).normalized(),
        "lower_arm_L": (_rest_w("hand_L") - _rest_w("lower_arm_L")).normalized(),
        "upper_arm_R": (_rest_w("lower_arm_R") - _rest_w("upper_arm_R")).normalized(),
        "lower_arm_R": (_rest_w("hand_R") - _rest_w("lower_arm_R")).normalized(),
        "upper_leg_L": (_rest_w("lower_leg_L") - _rest_w("upper_leg_L")).normalized(),
        "lower_leg_L": (_rest_w("foot_L") - _rest_w("lower_leg_L")).normalized(),
        "upper_leg_R": (_rest_w("lower_leg_R") - _rest_w("upper_leg_R")).normalized(),
        "lower_leg_R": (_rest_w("foot_R") - _rest_w("lower_leg_R")).normalized(),
    }
    # Rest anatomical torso frame: upright Z, left X!
    id_frame = Matrix.Identity(3)

    if arm.animation_data is None:
        arm.animation_data_create()
    act = bpy.data.actions.new(f"{arm.name}_T2M_{Path(npy_path).stem}")
    arm.animation_data.action = act

    anim_keys = [
        "hips", "spine", "chest", "neck", "head",
        "upper_arm_L", "lower_arm_L", "hand_L",
        "upper_arm_R", "lower_arm_R", "hand_R",
        "upper_leg_L", "lower_leg_L", "foot_L",
        "upper_leg_R", "lower_leg_R", "foot_R",
    ]
    for k in anim_keys:
        if k in bm and bm[k] in arm.pose.bones:
            arm.pose.bones[bm[k]].rotation_mode = "QUATERNION"

    q_prev: Dict[str, Quaternion] = {}
    f0 = int(frame_start)
    f1 = f0 + n_dst - 1

    # HumanML3D indices:
    # 0=pelvis, 1=L_hip, 2=R_hip, 3=spine1, 4=L_knee, 5=R_knee, 6=spine2, 7=L_ankle, 8=R_ankle,
    # 9=spine3, 10=L_foot, 11=R_foot, 12=neck, 13=L_collar, 14=R_collar, 15=head,
    # 16=L_shoulder, 17=R_shoulder, 18=L_elbow, 19=R_elbow, 20=L_wrist, 21=R_wrist
    for i in range(n_dst):
        fr = f0 + i
        J = [Vector((float(seq[i, k, 0]), float(seq[i, k, 1]), float(seq[i, k, 2]))) for k in range(22)]

        # 1) Hips position + exact orthonormal torso-pelvis frame (NO template.bvh tilt!)
        pb_hip = arm.pose.bones[bm["hips"]]
        hip_left = J[1] - J[2]
        hip_up = J[3] - J[0]
        r_hip = _orthonormal_frame(hip_up, hip_left)
        b_hip_rest_w = (arm.matrix_world.to_3x3() @ pb_hip.bone.matrix_local.to_3x3()).normalized()
        m_hip = (r_hip @ id_frame.transposed() @ b_hip_rest_w).to_4x4()
        m_hip.translation = Vector((J[0].x * hip_scale, J[0].y * hip_scale, dst_hip_rest_z + (J[0].z - src_hip0_z) * hip_scale))
        pb_hip.matrix = arm.matrix_world.inverted() @ m_hip
        bpy.context.view_layer.update()
        if "hips" in q_prev and pb_hip.rotation_quaternion.dot(q_prev["hips"]) < 0.0:
            pb_hip.rotation_quaternion.negate()
        q_prev["hips"] = pb_hip.rotation_quaternion.copy()
        pb_hip.keyframe_insert("location", frame=fr)
        pb_hip.keyframe_insert("rotation_quaternion", frame=fr)

        # 2) Spine, Chest, Neck, Head via clean orthonormal frames (ZERO barrel-chest / backward head!)
        sh_left = J[16] - J[17]
        r_spine = _orthonormal_frame(J[6] - J[3], hip_left.lerp(sh_left, 0.45))
        r_chest = _orthonormal_frame(J[12] - J[6], sh_left)
        r_neck = _orthonormal_frame(J[12] - J[9], sh_left)
        # Keep head upright-aligned to chest/neck with mild tilt (prevents HumanML3D forward crown dot from snapping neck!)
        q_ch = r_chest.to_quaternion()
        q_raw_hd = _orthonormal_frame(J[15] - J[12], sh_left).to_quaternion()
        r_head = q_ch.slerp(q_raw_hd, 0.30).to_matrix()

        for k, rm in (("spine", r_spine), ("chest", r_chest), ("neck", r_neck), ("head", r_head)):
            pb = arm.pose.bones[bm[k]]
            _apply_frame_rot(pb, arm, rm, id_frame, q_prev, k)
            pb.keyframe_insert("rotation_quaternion", frame=fr)

        # 3) Exact parent->child vector alignment on arms & legs (NO IK approximation!)
        limb_pairs = (
            ("upper_arm_L", J[18] - J[16]),
            ("lower_arm_L", J[20] - J[18]),
            ("upper_arm_R", J[19] - J[17]),
            ("lower_arm_R", J[21] - J[19]),
            ("upper_leg_L", J[4] - J[1]),
            ("lower_leg_L", J[7] - J[4]),
            ("upper_leg_R", J[5] - J[2]),
            ("lower_leg_R", J[8] - J[5]),
        )
        for k, vec in limb_pairs:
            if vec.length < 1e-4:
                continue
            pb = arm.pose.bones[bm[k]]
            _swing_to_dir(pb, arm, child_dirs[k], vec, q_prev, k)
            pb.keyframe_insert("rotation_quaternion", frame=fr)

        # 4) Feet match ankle->toe pitch cleanly; wrists continue forearm smoothly (zero 90° snap!)
        for side, i_ank, i_toe in (("L", 7, 10), ("R", 8, 11)):
            fv = J[i_toe] - J[i_ank]
            if fv.length > 1e-4:
                pb_f = arm.pose.bones[bm["foot_" + side]]
                _swing_to_dir(pb_f, arm, Vector((0.0, -0.92, -0.39)).normalized(), fv, q_prev, "foot_" + side)
                pb_f.keyframe_insert("rotation_quaternion", frame=fr)
            pb_h = arm.pose.bones[bm["hand_" + side]]
            pb_h.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
            pb_h.keyframe_insert("rotation_quaternion", frame=fr)

    # Ground lowest mesh contact cleanly to Z=0 (one constant Z offset across clip)
    if ground_feet and character.get("meshes"):
        min_z = 999.0
        dg = bpy.context.evaluated_depsgraph_get()
        body_m = next((m for m in character["meshes"] if "body" in m.name.lower()), character["meshes"][0])
        for f in range(f0, f1 + 1, max(1, (f1 - f0) // 20)):
            sc.frame_set(f)
            me_ev = body_m.evaluated_get(dg).to_mesh()
            if me_ev.vertices:
                min_z = min(min_z, min((body_m.matrix_world @ v.co).z for v in me_ev.vertices))
            body_m.evaluated_get(dg).to_mesh_clear()
        if min_z < 900.0 and abs(min_z) > 1e-3:
            arm.location.z -= min_z

    # Anatomical hands + expressions + blink + gentle settled hair springs!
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
            for bf in range(f0 + 26, f1 - 6, 62):
                for df, v in ((-1, 0.0), (0, 1.0), (2, 1.0), (4, 0.0)):
                    blink_k.value = v
                    blink_k.keyframe_insert("value", frame=bf + df)

    sp_count = bake_springs(arm, f0, f1) if bake_hair_springs else 0
    if step_twos >= 2:
        from engine.camera.timing_curves import set_character_stepped_timing
        set_character_stepped_timing(arm, on_frames=step_twos)

    sc.frame_start = f0
    sc.frame_end = f1
    sc.frame_set(f0)
    traj = analyze_trajectory(character, f0, f1)
    return {
        "retarget": {"mode": "direct_3d_joints", "frame_range": [f0, f1], "hip_scale": round(hip_scale, 4)},
        "spring_bones": sp_count,
        "trajectory": traj,
    }


def apply_t2m_bvh_to_character(
    bvh_path: str | Path,
    character: dict,
    *,
    frame_start: int = 1,
    hand_preset: str = "fist",
    expression: Optional[Dict[str, float]] = None,
    step_twos: int = 0,
    bake_hair_springs: bool = True,
    center_xy: bool = True,
    ground_feet: bool = True,
) -> Dict[str, object]:
    """Automatically prefer sibling `.npy` raw 3D joints when present; otherwise fall back to BVH import."""
    p = Path(bvh_path)
    npy = p.with_suffix(".npy")
    if npy.is_file():
        return apply_t2m_joints_to_character(
            npy, character, frame_start=frame_start, hand_preset=hand_preset,
            expression=expression, step_twos=step_twos,
            bake_hair_springs=bake_hair_springs, ground_feet=ground_feet,
        )
    arm = character["armature"]
    bm = character["bone_map"]
    for key in ("lower_arm_L", "lower_arm_R", "lower_leg_L", "lower_leg_R", "hand_L", "hand_R", "foot_L", "foot_R"):
        pb = arm.pose.bones.get(bm.get(key, ""))
        if pb:
            for c in pb.constraints:
                if c.type in ("IK", "COPY_ROTATION"):
                    c.influence = 0.0
    ret_info = retarget_bvh_to_character(
        p, character, frame_start=frame_start, scale=1.0, use_fps_scale=True,
        step_twos=step_twos, center_xy=center_xy, ground_feet=ground_feet,
    )
    f0, f1 = int(ret_info["frame_range"][0]), int(ret_info["frame_range"][1])
    for side in ("L", "R"):
        apply_hand_preset(arm, side, hand_preset, frame=f0)
    sp_count = bake_springs(arm, f0, f1) if bake_hair_springs else 0
    return {"retarget": ret_info, "spring_bones": sp_count, "trajectory": analyze_trajectory(character, f0, f1)}
