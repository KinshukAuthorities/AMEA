"""Universal world-space BVH mocap retargeter for AMEA Studio v3 rigged anime characters.

Uses rest-pose vector alignment (eliminating A-stance vs T-pose splay mismatches such as CMU BVH legs)
combined with full 3D world-space rotation deltas so elbow/knee/shoulder twists stay anatomically accurate
even when source and target bone local axes differ completely (e.g. CMU BVH -> VRM 1.0 glTF bones).
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
import bpy
from mathutils import Matrix, Quaternion, Vector

from engine.camera.timing_curves import set_character_stepped_timing

# Canonical bone name -> common BVH joint aliases (CMU, Mixamo, SFU, Bandai, generic)
BVH_JOINT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "hips": ("Hips", "hips", "pelvis", "root", "hip"),
    "spine": ("Spine", "LowerBack", "spine", "abdomen", "torso"),
    "chest": ("Spine1", "Spine2", "Chest", "chest", "chest1", "UpperBack"),
    "neck": ("Neck", "Neck1", "neck"),
    "head": ("Head", "head"),
    "shoulder_L": ("LeftShoulder", "lCollar", "L_Shoulder", "clavicle_l", "shoulder_L"),
    "upper_arm_L": ("LeftArm", "LeftUpperArm", "lShldr", "L_UpperArm", "upperarm_l", "upper_arm_L"),
    "lower_arm_L": ("LeftForeArm", "LeftLowerArm", "lForeArm", "L_LowerArm", "lowerarm_l", "lower_arm_L"),
    "hand_L": ("LeftHand", "lHand", "L_Hand", "hand_l", "hand_L"),
    "shoulder_R": ("RightShoulder", "rCollar", "R_Shoulder", "clavicle_r", "shoulder_R"),
    "upper_arm_R": ("RightArm", "RightUpperArm", "rShldr", "R_UpperArm", "upperarm_r", "upper_arm_R"),
    "lower_arm_R": ("RightForeArm", "RightLowerArm", "rForeArm", "R_LowerArm", "lowerarm_r", "lower_arm_R"),
    "hand_R": ("RightHand", "rHand", "R_Hand", "hand_r", "hand_R"),
    "upper_leg_L": ("LeftUpLeg", "LeftUpperLeg", "lThigh", "L_UpLeg", "thigh_l", "upper_leg_L"),
    "lower_leg_L": ("LeftLeg", "LeftLowerLeg", "lShin", "L_Leg", "calf_l", "lower_leg_L"),
    "foot_L": ("LeftFoot", "lFoot", "L_Foot", "foot_l", "foot_L"),
    "upper_leg_R": ("RightUpLeg", "RightUpperLeg", "rThigh", "R_UpLeg", "thigh_r", "upper_leg_R"),
    "lower_leg_R": ("RightLeg", "RightLowerLeg", "rShin", "R_Leg", "calf_r", "lower_leg_R"),
    "foot_R": ("RightFoot", "rFoot", "R_Foot", "foot_r", "foot_R"),
}

# Child bone mapping for rest-vector alignment (removes A-stance/T-pose splay differences cleanly!)
LIMB_CHILD_MAP: Dict[str, str] = {
    "upper_arm_L": "lower_arm_L",
    "lower_arm_L": "hand_L",
    "upper_arm_R": "lower_arm_R",
    "lower_arm_R": "hand_R",
    "upper_leg_L": "lower_leg_L",
    "lower_leg_L": "foot_L",
    "upper_leg_R": "lower_leg_R",
    "lower_leg_R": "foot_R",
}

# Top-down topological ordering so parent matrices are always finalized before children
HIERARCHY_ORDER: Tuple[str, ...] = (
    "hips", "spine", "chest", "neck", "head",
    "shoulder_L", "upper_arm_L", "lower_arm_L", "hand_L",
    "shoulder_R", "upper_arm_R", "lower_arm_R", "hand_R",
    "upper_leg_L", "lower_leg_L", "foot_L",
    "upper_leg_R", "lower_leg_R", "foot_R",
)


def _match_bvh_bones(bone_map: Dict[str, str], src_bones: set[str]) -> Dict[str, Tuple[str, str]]:
    """Return {canon: (src_bone_name, dst_bone_name)} for all matching humanoid bones."""
    matched: Dict[str, Tuple[str, str]] = {}
    for canon, dst_name in bone_map.items():
        cands = (dst_name, canon, canon.replace("_", "")) + BVH_JOINT_ALIASES.get(canon, ())
        src_name = next((c for c in cands if c in src_bones), None)
        if src_name:
            matched[canon] = (src_name, dst_name)
    return matched


def retarget_bvh_to_character(
    bvh_path: str | Path,
    character: Dict[str, object],
    *,
    frame_start: int = 1,
    frame_end: Optional[int] = None,
    step_twos: int = 0,
    scale: float = 0.056,
    use_fps_scale: bool = True,
    center_xy: bool = True,
    ground_feet: bool = True,
    extra_follow_bones: Optional[Dict[str, str]] = None,
    z_offset_deg: float = 0.0,
) -> Dict[str, object]:
    """Import a stunt-actor .bvh mocap clip and retarget via world-space rest-offset + limb alignment.

    Parameters
    ----------
    extra_follow_bones:
        Optional `{dst_secondary_bone: canon_driver_bone}` (e.g. `{"J_Aim_L_TopsUpperArm": "upper_arm_L"}`)
        so VRoid/VRM sleeve or coat aim bones track the upper arm motion seamlessly with zero shoulder gap.
    """
    p = Path(bvh_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(p)
    target_arm: Optional[bpy.types.Object] = character.get("armature")  # type: ignore[assignment]
    if target_arm is None:
        raise ValueError("Character has no armature")

    before = set(bpy.data.objects.keys())
    bpy.ops.import_anim.bvh(
        filepath=str(p),
        global_scale=scale,
        frame_start=frame_start,
        use_fps_scale=use_fps_scale,
        update_scene_duration=False,
    )
    src_arm = next(
        (bpy.data.objects[k] for k in bpy.data.objects.keys() if k not in before and bpy.data.objects[k].type == "ARMATURE"),
        None,
    )
    if src_arm is None:
        raise RuntimeError("BVH import produced no armature")

    sc = bpy.context.scene
    src_end = int(sc.frame_end)
    if src_arm.animation_data and src_arm.animation_data.action:
        rng = src_arm.animation_data.action.frame_range
        src_end = max(frame_start + 1, int(rng[1]))
    f_end = min(src_end, int(frame_end)) if frame_end is not None else src_end

    if abs(z_offset_deg) > 1e-4:
        import math
        src_arm.rotation_euler.z += math.radians(z_offset_deg)

    bpy.context.view_layer.update()
    src_bones = set(src_arm.data.bones.keys())
    bone_map: Dict[str, str] = character.get("bone_map", {})  # type: ignore[assignment]
    matched = _match_bvh_bones(bone_map, src_bones)
    if not matched:
        bpy.data.objects.remove(src_arm, do_unlink=True)
        raise RuntimeError(f"No matching humanoid bones found between BVH ({sorted(src_bones)[:8]}...) and target rig")

    # Precompute rest-pose world rotation matrices and limb alignment offsets (A-stance -> straight rest legs!)
    src_arm_rot3 = src_arm.matrix_world.to_3x3().normalized()
    dst_arm_rot3 = target_arm.matrix_world.to_3x3().normalized()
    src_rest_w: Dict[str, Matrix] = {}
    dst_rest_w: Dict[str, Matrix] = {}
    align_m: Dict[str, Matrix] = {}

    for canon, (s_nm, d_nm) in matched.items():
        sb = src_arm.data.bones[s_nm]
        db = target_arm.data.bones[d_nm]
        src_rest_w[canon] = (src_arm_rot3 @ sb.matrix_local.to_3x3()).normalized()
        dst_rest_w[canon] = (dst_arm_rot3 @ db.matrix_local.to_3x3()).normalized()

    for canon, child_canon in LIMB_CHILD_MAP.items():
        if canon in matched and child_canon in matched:
            s_nm, d_nm = matched[canon]
            sc_nm, dc_nm = matched[child_canon]
            vs = (src_arm.matrix_world @ src_arm.data.bones[sc_nm].head_local) - (src_arm.matrix_world @ src_arm.data.bones[s_nm].head_local)
            vd = (target_arm.matrix_world @ target_arm.data.bones[dc_nm].head_local) - (target_arm.matrix_world @ target_arm.data.bones[d_nm].head_local)
            if vs.length > 1e-4 and vd.length > 1e-4:
                # Sends target rest limb vector onto source rest limb vector so R_src_delta @ align sends straight -> straight!
                align_m[canon] = vd.normalized().rotation_difference(vs.normalized()).to_matrix()
            else:
                align_m[canon] = Matrix.Identity(3)
        else:
            align_m[canon] = Matrix.Identity(3)

    # Compute leg-length ratio so pelvis translation matches target character proportions cleanly
    hip_scale = 1.0
    if "hips" in matched and "upper_leg_L" in matched and "foot_L" in matched:
        s_leg = (
            (src_arm.matrix_world @ src_arm.data.bones[matched["upper_leg_L"][0]].head_local)
            - (src_arm.matrix_world @ src_arm.data.bones[matched["foot_L"][0]].head_local)
        ).length
        d_leg = (
            (target_arm.matrix_world @ target_arm.data.bones[matched["upper_leg_L"][1]].head_local)
            - (target_arm.matrix_world @ target_arm.data.bones[matched["foot_L"][1]].head_local)
        ).length
        if s_leg > 1e-4 and d_leg > 1e-4:
            hip_scale = d_leg / s_leg

    # Prepare target action cleanly & ensure quaternion rotation mode on all animated bones
    if target_arm.animation_data is None:
        target_arm.animation_data_create()
    act = bpy.data.actions.new(f"{target_arm.name}_Mocap_{p.stem}")
    target_arm.animation_data.action = act

    follow_map = {k: v for k, v in (extra_follow_bones or {}).items() if k in target_arm.pose.bones and v in matched}
    follow_rest_w: Dict[str, Matrix] = {
        fnm: (dst_arm_rot3 @ target_arm.data.bones[fnm].matrix_local.to_3x3()).normalized()
        for fnm in follow_map
    }

    for _, d_nm in matched.values():
        target_arm.pose.bones[d_nm].rotation_mode = "QUATERNION"
    for fnm in follow_map:
        target_arm.pose.bones[fnm].rotation_mode = "QUATERNION"

    # Sample frame 1 reference pelvis pos so character stays centered at origin
    sc.frame_set(frame_start)
    bpy.context.view_layer.update()
    hip_canon = "hips" if "hips" in matched else None
    src_hip0 = (src_arm.matrix_world @ src_arm.pose.bones[matched["hips"][0]].head).copy() if hip_canon else Vector()
    dst_hip_rest_w = (target_arm.matrix_world @ target_arm.data.bones[matched["hips"][1]].head_local).copy() if hip_canon else Vector()
    # Ground adjustment offset: align mocap standing hips height cleanly to target character rest hips
    src_hip_rest_z = src_hip0.z if hip_canon else 0.0
    dst_hip_rest_z = dst_hip_rest_w.z if hip_canon else 0.0

    # Retarget frame-by-frame (fast direct matrix baking with zero constraint fights!)
    prev_quats: Dict[str, Quaternion] = {}
    ordered_canons = [c for c in HIERARCHY_ORDER if c in matched]

    for f in range(frame_start, f_end + 1):
        sc.frame_set(f)
        bpy.context.view_layer.update()

        # Pre-cache source world deltas for this frame
        src_deltas: Dict[str, Matrix] = {}
        for canon in ordered_canons:
            s_nm = matched[canon][0]
            r_cur = (src_arm.matrix_world.to_3x3() @ src_arm.pose.bones[s_nm].matrix.to_3x3()).normalized()
            src_deltas[canon] = r_cur @ src_rest_w[canon].transposed()

        # Apply pelvis translation + rotations top-down
        if hip_canon:
            s_hip_nm, d_hip_nm = matched[hip_canon]
            pb_hip = target_arm.pose.bones[d_hip_nm]
            s_hip_cur = src_arm.matrix_world @ src_arm.pose.bones[s_hip_nm].head
            delta = (s_hip_cur - src_hip0) * hip_scale
            tx = (dst_hip_rest_w.x + delta.x) if center_xy else (s_hip_cur.x * hip_scale)
            ty = (dst_hip_rest_w.y + delta.y) if center_xy else (s_hip_cur.y * hip_scale)
            tz = dst_hip_rest_z + (s_hip_cur.z - src_hip_rest_z) * hip_scale
            target_hip_m = (src_deltas[hip_canon] @ dst_rest_w[hip_canon]).to_4x4()
            target_hip_m.translation = Vector((tx, ty, tz))
            pb_hip.matrix = target_arm.matrix_world.inverted() @ target_hip_m
            bpy.context.view_layer.update()

            pb_hip.keyframe_insert("location", frame=f)
            if hip_canon in prev_quats and pb_hip.rotation_quaternion.dot(prev_quats[hip_canon]) < 0.0:
                pb_hip.rotation_quaternion.negate()
            prev_quats[hip_canon] = pb_hip.rotation_quaternion.copy()
            pb_hip.keyframe_insert("rotation_quaternion", frame=f)

        # Remaining bones top-down
        for canon in ordered_canons:
            if canon == hip_canon:
                continue
            _, d_nm = matched[canon]
            pb = target_arm.pose.bones[d_nm]
            am = align_m.get(canon, Matrix.Identity(3))
            r_tgt_w = (src_deltas[canon] @ am @ dst_rest_w[canon]).normalized()
            m_tgt = r_tgt_w.to_4x4()
            m_tgt.translation = (target_arm.matrix_world @ pb.matrix.translation)
            pb.matrix = target_arm.matrix_world.inverted() @ m_tgt
            bpy.context.view_layer.update()
            if canon in prev_quats and pb.rotation_quaternion.dot(prev_quats[canon]) < 0.0:
                pb.rotation_quaternion.negate()
            prev_quats[canon] = pb.rotation_quaternion.copy()
            pb.keyframe_insert("rotation_quaternion", frame=f)

        # Optional secondary follow bones (e.g. VRM loose sleeve aim bones!)
        for fnm, drv_canon in follow_map.items():
            pb_f = target_arm.pose.bones[fnm]
            am = align_m.get(drv_canon, Matrix.Identity(3))
            r_f = (src_deltas[drv_canon] @ am @ follow_rest_w[fnm]).normalized()
            m_f = r_f.to_4x4()
            m_f.translation = target_arm.matrix_world @ pb_f.matrix.translation
            pb_f.matrix = target_arm.matrix_world.inverted() @ m_f
            bpy.context.view_layer.update()
            if fnm in prev_quats and pb_f.rotation_quaternion.dot(prev_quats[fnm]) < 0.0:
                pb_f.rotation_quaternion.negate()
            prev_quats[fnm] = pb_f.rotation_quaternion.copy()
            pb_f.keyframe_insert("rotation_quaternion", frame=f)

    # Ground feet cleanly across the clip (single Z offset so lowest sole touches Z=0 without floating/sinking)
    if ground_feet and character.get("meshes"):
        min_z = 999.0
        sample_step = max(1, (f_end - frame_start) // 16)
        dg = bpy.context.evaluated_depsgraph_get()
        body_m = next((m for m in character["meshes"] if "body" in m.name.lower()), character["meshes"][0])  # type: ignore[index]
        for f in range(frame_start, f_end + 1, sample_step):
            sc.frame_set(f)
            me_ev = body_m.evaluated_get(dg).to_mesh()
            if me_ev.vertices:
                zs = [(body_m.matrix_world @ v.co).z for v in me_ev.vertices]
                min_z = min(min_z, min(zs))
            body_m.evaluated_get(dg).to_mesh_clear()
        if min_z < 900.0 and abs(min_z) > 1e-3:
            target_arm.location.z -= min_z

    bpy.data.objects.remove(src_arm, do_unlink=True)
    if step_twos >= 2:
        set_character_stepped_timing(target_arm, on_frames=step_twos)

    sc.frame_start = frame_start
    sc.frame_end = f_end
    sc.frame_set(frame_start)
    return {
        "matched_bones": [(matched[c][0], matched[c][1]) for c in ordered_canons],
        "follow_bones": list(follow_map.items()),
        "frame_range": [frame_start, f_end],
        "hip_scale": round(hip_scale, 4),
    }
