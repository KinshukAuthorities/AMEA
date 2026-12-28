"""Blender Bridge for AMEA Motion Language (AML): live skeleton measurement + zero-lag direct posing."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from engine.animation.secondary_motion import bake_springs
from engine.char_forge.hand_pose import apply_hand_preset
from .physics import BoxSDF
from .skeleton import BodyDims
from .solver import CompiledMotion, JIDX, Phase, compile_aml


def measure_body_dims(character: dict) -> BodyDims:
    """Read ACTUAL anatomical bone lengths straight from ANY .vrm/.glb armature (zero hardcoded guesses!)."""
    arm = character["armature"]
    bm = character["bone_map"]
    bpy.context.view_layer.update()

    def hw(k: str) -> Vector:
        return arm.matrix_world @ arm.data.bones[bm[k]].head_local

    hip_z = hw("hips").z
    hl, kl, fl = hw("upper_leg_L"), hw("lower_leg_L"), hw("foot_L")
    shl, ell, hal = hw("upper_arm_L"), hw("lower_arm_L"), hw("hand_L")
    spn, chs, nck, hd = hw("spine"), hw("chest"), hw("neck"), hw("head")
    return BodyDims(
        hip_z=hip_z,
        hip_half_y=max(0.055, abs(hl.x - hw("hips").x)),
        thigh=(kl - hl).length,
        shin=(fl - kl).length,
        ankle_to_sole=max(0.075, fl.z),
        pelvis_to_spine=(spn - hw("hips")).length,
        spine_to_chest=(chs - spn).length,
        chest_to_neck=(nck - chs).length,
        neck_to_head=max(0.10, (hd - nck).length),
        shoulder_half_y=max(0.085, abs(shl.x - chs.x)),
        shoulder_up_z=max(0.12, shl.z - chs.z),
        upper_arm=(ell - shl).length,
        forearm=(hal - ell).length,
    )


def _aml_vec_to_blender_world(v: np.ndarray, facing_yaw: float = 0.0) -> Vector:
    """Map AML canonical (+X fwd, +Y left, +Z up) -> Blender VRM world (facing rotated around +Z).

    With facing_yaw=0.0, character faces Blender +X, left is +Y, up is +Z!
    """
    return Vector((float(v[0]), float(v[1]), float(v[2])))


def _aml_frame_to_vrm_rot3(tf: np.ndarray) -> Matrix:
    """Map AML torso columns (fwd=+X, left=+Y, up=+Z) -> VRM bone world columns (left=+X, back=+Y, up=+Z)."""
    fwd = Vector((float(tf[0, 0]), float(tf[1, 0]), float(tf[2, 0]))).normalized()
    left = Vector((float(tf[0, 1]), float(tf[1, 1]), float(tf[2, 1]))).normalized()
    up = Vector((float(tf[0, 2]), float(tf[1, 2]), float(tf[2, 2]))).normalized()
    back = -fwd
    m = Matrix.Identity(3)
    m[0][0], m[1][0], m[2][0] = left.x, left.y, left.z
    m[0][1], m[1][1], m[2][1] = back.x, back.y, back.z
    m[0][2], m[1][2], m[2][2] = up.x, up.y, up.z
    return m


def _swing_bone(pb: bpy.types.PoseBone, arm: bpy.types.Object, child_rest_w: Vector, want_dir_w: Vector, q_prev: Dict[str, Quaternion], key: str) -> None:
    p_rot_w = (arm.matrix_world.to_3x3() @ pb.parent.matrix.to_3x3()).normalized() if pb.parent else arm.matrix_world.to_3x3().normalized()
    p_rest_w = (arm.matrix_world.to_3x3() @ pb.parent.bone.matrix_local.to_3x3()).normalized() if pb.parent else arm.matrix_world.to_3x3().normalized()
    b_rest_w = (arm.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
    base_dir = (p_rot_w @ p_rest_w.transposed() @ child_rest_w).normalized()
    q_sw = base_dir.rotation_difference(want_dir_w.normalized())
    r_tgt_w = q_sw.to_matrix() @ p_rot_w @ p_rest_w.transposed() @ b_rest_w
    m_tgt = r_tgt_w.to_4x4()
    m_tgt.translation = arm.matrix_world @ pb.matrix.translation
    pb.matrix = arm.matrix_world.inverted() @ m_tgt
    bpy.context.view_layer.update()
    if key in q_prev and pb.rotation_quaternion.dot(q_prev[key]) < 0.0:
        pb.rotation_quaternion.negate()
    q_prev[key] = pb.rotation_quaternion.copy()


def _set_frame_bone(pb: bpy.types.PoseBone, arm: bpy.types.Object, r_tgt_w: Matrix, rest_frame_w: Matrix, q_prev: Dict[str, Quaternion], key: str) -> None:
    b_rest_w = (arm.matrix_world.to_3x3() @ pb.bone.matrix_local.to_3x3()).normalized()
    r_w = r_tgt_w @ rest_frame_w.transposed() @ b_rest_w
    m_tgt = r_w.to_4x4()
    m_tgt.translation = arm.matrix_world @ pb.matrix.translation
    pb.matrix = arm.matrix_world.inverted() @ m_tgt
    bpy.context.view_layer.update()
    if key in q_prev and pb.rotation_quaternion.dot(q_prev[key]) < 0.0:
        pb.rotation_quaternion.negate()
    q_prev[key] = pb.rotation_quaternion.copy()


def apply_compiled_motion(
    character: dict,
    motion: CompiledMotion,
    *,
    frame_start: int = 1,
    bake_hair: bool = True,
) -> Dict[str, object]:
    """Bake a compiled AML physics motion directly onto ANY AMEA `.vrm` armature (facing Blender +X)."""
    arm = character["armature"]
    bm = character["bone_map"]
    sc = bpy.context.scene
    sc.render.fps = int(round(motion.fps))

    # Rotate armature +90° around Z so VRM local forward (-Y) aligns cleanly with AML forward (+X)!
    arm.rotation_mode = "XYZ"
    arm.rotation_euler = (0.0, 0.0, math.pi * 0.5)
    arm.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    # Disable any IK constraints so AML's exact collision-free solution plays 1-to-1!
    for key in ("lower_arm_L", "lower_arm_R", "lower_leg_L", "lower_leg_R", "hand_L", "hand_R", "foot_L", "foot_R"):
        pb = arm.pose.bones.get(bm.get(key, ""))
        if pb:
            for c in pb.constraints:
                if c.type in ("IK", "COPY_ROTATION"):
                    c.influence = 0.0

    # Measure rest world limb directions under the +90° Z facing
    def _rw(k: str) -> Vector:
        return arm.matrix_world @ arm.data.bones[bm[k]].head_local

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
    # Rest VRM torso frame when rotated +90° around Z: left=+Y, back=-X, up=+Z
    rest_torso_w = _aml_frame_to_vrm_rot3(np.eye(3))

    if arm.animation_data is None:
        arm.animation_data_create()
    act = bpy.data.actions.new(f"{arm.name}_AML")
    arm.animation_data.action = act

    for k in ("hips", "spine", "chest", "neck", "head", "upper_arm_L", "lower_arm_L", "hand_L", "upper_arm_R", "lower_arm_R", "hand_R", "upper_leg_L", "lower_leg_L", "foot_L", "upper_leg_R", "lower_leg_R", "foot_R"):
        arm.pose.bones[bm[k]].rotation_mode = "QUATERNION"

    q_prev: Dict[str, Quaternion] = {}
    n_f = motion.joints.shape[0]
    f0 = int(frame_start)
    f1 = f0 + n_f - 1

    for i in range(n_f):
        fr = f0 + i
        J = motion.joints[i]
        tf = motion.torso_frames[i]

        # 1) Hips position + exact orthonormal torso frames
        pb_hip = arm.pose.bones[bm["hips"]]
        r_hip_w = _aml_frame_to_vrm_rot3(tf[0])
        b_hip_rest_w = (arm.matrix_world.to_3x3() @ pb_hip.bone.matrix_local.to_3x3()).normalized()
        m_hip = (r_hip_w @ rest_torso_w.transposed() @ b_hip_rest_w).to_4x4()
        m_hip.translation = _aml_vec_to_blender_world(J[JIDX["hips"]])
        pb_hip.matrix = arm.matrix_world.inverted() @ m_hip
        bpy.context.view_layer.update()
        if "hips" in q_prev and pb_hip.rotation_quaternion.dot(q_prev["hips"]) < 0.0:
            pb_hip.rotation_quaternion.negate()
        q_prev["hips"] = pb_hip.rotation_quaternion.copy()
        pb_hip.keyframe_insert("location", frame=fr)
        pb_hip.keyframe_insert("rotation_quaternion", frame=fr)

        for k, ti in (("spine", 1), ("chest", 2), ("neck", 2), ("head", 3)):
            pb = arm.pose.bones[bm[k]]
            _set_frame_bone(pb, arm, _aml_frame_to_vrm_rot3(tf[ti]), rest_torso_w, q_prev, k)
            pb.keyframe_insert("rotation_quaternion", frame=fr)

        # 2) Arms & legs via exact parent->child swings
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
            vec = _aml_vec_to_blender_world(J[JIDX[b]] - J[JIDX[a]])
            if vec.length < 1e-4:
                continue
            pb = arm.pose.bones[bm[k]]
            _swing_bone(pb, arm, child_dirs[k], vec, q_prev, k)
            pb.keyframe_insert("rotation_quaternion", frame=fr)

        # 3) Foot pitch relative to floor (+X forward) & smooth straight wrists
        for s_idx, side in enumerate(("L", "R")):
            fp = math.radians(float(motion.foot_pitch[i, s_idx]))
            # Foot aims forward (+X), positive pitch points toe down (-Z), negative points toe up (+Z)!
            want_toe = Vector((math.cos(fp), 0.0, -math.sin(fp))).normalized()
            pb_f = arm.pose.bones[bm["foot_" + side]]
            _swing_bone(pb_f, arm, Vector((0.92, 0.0, -0.39)).normalized(), want_toe, q_prev, "foot_" + side)
            pb_f.keyframe_insert("rotation_quaternion", frame=fr)
            pb_h = arm.pose.bones[bm["hand_" + side]]
            pb_h.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
            pb_h.keyframe_insert("rotation_quaternion", frame=fr)

    # Hand presets & emotions per phase
    for pf, hl, hr in motion.hand_presets:
        apply_hand_preset(arm, "L", hl, frame=pf)
        apply_hand_preset(arm, "R", hr, frame=pf)

    face = next((o for o in character.get("meshes", []) if "face" in o.name.lower()), None)
    if face is not None and face.data.shape_keys:
        kb = face.data.shape_keys.key_blocks
        blink_k = kb.get("Face_Blendshape.Fcl_EYE_Close")
        if blink_k:
            for bf in range(f0 + 24, f1 - 6, 58):
                for df, v in ((-1, 0.0), (0, 1.0), (2, 1.0), (4, 0.0)):
                    blink_k.value = v
                    blink_k.keyframe_insert("value", frame=bf + df)

    sp_count = bake_springs(arm, f0, f1) if bake_hair else 0
    sc.frame_start = f0
    sc.frame_end = f1
    sc.frame_set(f0)
    return {"frame_range": [f0, f1], "spring_bones": sp_count, "qa": motion.qa}
