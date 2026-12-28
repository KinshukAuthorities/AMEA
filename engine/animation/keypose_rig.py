"""Default general-purpose key-pose animation toolkit for AMEA Character Forge / VRM rigs.

Provides gimbal-free world-space bone math, exact rest-rig & held-weapon measurement, yaw-aware
knee/elbow pole solvers, reach clamping, analytical weapon-to-weapon clash solving, Blender 5.2
Slotted-Action baking (including ShapeKey ID-block handling), hemisphere-continuous quaternions,
and biomechanical self-auditing — zero hardcoded character names or scene choreography.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from engine.core.motion_clip import bake


def body_frame_q(yaw_deg: float, pitch_deg: float = 0.0, roll_deg: float = 0.0):
    """World-space rotation delta for a humanoid whose rest pose faces -Y (left +X, up +Z).

    pitch_deg > 0 leans torso forward toward facing direction.
    roll_deg  > 0 tilts torso toward fighter's right side.
    """
    from mathutils import Quaternion, Vector

    qz = Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(yaw_deg))
    qx = Quaternion(Vector((1.0, 0.0, 0.0)), math.radians(-pitch_deg))
    qy = Quaternion(Vector((0.0, -1.0, 0.0)), math.radians(roll_deg))
    return qz @ qx @ qy


def local_pt_from_body(origin, yaw_deg: float, fwd: float, right: float, up: float):
    """Convert fighter-relative (fwd, right, up) offset into world coordinates."""
    from mathutils import Quaternion, Vector

    qz = Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(yaw_deg))
    return Vector(origin) + (qz @ Vector((-right, -fwd, up)))


def dir_from_body(yaw_deg: float, fwd: float, right: float, up: float):
    """Convert fighter-relative (fwd, right, up) direction into a unit world vector."""
    from mathutils import Quaternion, Vector

    qz = Quaternion(Vector((0.0, 0.0, 1.0)), math.radians(yaw_deg))
    v = qz @ Vector((-right, -fwd, up))
    return v.normalized() if v.length > 1e-6 else Vector((0.0, 0.0, 1.0))


def arm_space_delta_to_local(pb, arm_delta_q, parent_cum_arm_q):
    """Convert a desired armature-space rotation delta into bone-local quaternion."""
    rest_q = pb.bone.matrix_local.to_quaternion()
    return (parent_cum_arm_q @ rest_q).inverted() @ (arm_delta_q @ rest_q)


def world_delta_to_arm_delta(arm, world_delta_q):
    aq = arm.matrix_world.to_quaternion()
    return aq.inverted() @ world_delta_q @ aq


def set_hips_world(arm, hips_name: str, world_pos, world_delta_q):
    """Place hips bone at an exact world-space position & rotation delta (safe under arm.scale)."""
    from mathutils import Quaternion

    pb = arm.pose.bones[hips_name]
    arm_pos = arm.matrix_world.inverted() @ world_pos
    pb.location = pb.bone.matrix_local.inverted() @ arm_pos
    arm_q = world_delta_to_arm_delta(arm, world_delta_q)
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = arm_space_delta_to_local(pb, arm_q, Quaternion((1.0, 0.0, 0.0, 0.0)))
    return arm_q


def clamp_arm_reach(shoulder_w, target_w, max_reach: float, min_reach: float = 0.14):
    d = target_w - shoulder_w
    ln = d.length
    if ln > max_reach and ln > 1e-5:
        return shoulder_w + d * (max_reach / ln)
    if ln < min_reach and ln > 1e-5:
        return shoulder_w + d * (min_reach / ln)
    return target_w


def clamp_leg_reach(hip_w, foot_w, max_reach: float):
    d = foot_w - hip_w
    ln = d.length
    if ln > max_reach and ln > 1e-5:
        return hip_w + d * (max_reach / ln)
    return foot_w


def compute_elbow_pole(sh_w, hand_w, yaw_deg: float, side: str, mode: str = "guard"):
    """Singularity-proof yaw-relative elbow pole (keeps elbows below shoulder unless mode='overhead')."""
    sgn = 1.0 if side.upper() == "L" else -1.0
    if mode == "overhead":
        pref = dir_from_body(yaw_deg, fwd=-0.10, right=-sgn * 0.52, up=0.35)
    elif mode == "slash_high":
        pref = dir_from_body(yaw_deg, fwd=-0.18, right=-sgn * 0.65, up=-0.22)
    elif mode == "guard":
        pref = dir_from_body(yaw_deg, fwd=0.12, right=-sgn * 0.55, up=-0.52)
    else:
        pref = dir_from_body(yaw_deg, fwd=-0.42, right=-sgn * 0.54, up=-0.62)
    v = hand_w - sh_w
    if v.length > 0.03:
        u = v.normalized()
        perp = pref - u * pref.dot(u)
        if perp.length < 0.12:
            perp = dir_from_body(yaw_deg, fwd=-0.35, right=-sgn * 0.58, up=-0.72)
            perp = perp - u * perp.dot(u)
        pref = perp.normalized() * 0.52
    pole = sh_w + pref
    if mode != "overhead":
        pole.z = min(pole.z, sh_w.z - 0.05)
    return pole


def compute_knee_pole(hip_w, foot_w, yaw_deg: float, side: str, flare_deg: float = 14.0, up_bias: float = 0.14):
    """Yaw-relative knee pole keeping knees tracking cleanly over toes (zero inverted knees)."""
    sgn = 1.0 if side.upper() == "L" else -1.0
    knee_dir = dir_from_body(yaw_deg - sgn * flare_deg, fwd=1.0, right=0.0, up=up_bias)
    mid = hip_w.lerp(foot_w, 0.45)
    return mid + knee_dir * 0.72


def hemisphere_quat_array(quats: Sequence[Any]) -> np.ndarray:
    """Convert Blender Quaternion sequence into hemisphere-continuous (N, 4) wxyz NumPy array."""
    arr = np.zeros((len(quats), 4), dtype=np.float64)
    prev = None
    for i, q in enumerate(quats):
        qc = q.copy()
        if prev is not None and prev.dot(qc) < 0.0:
            qc.negate()
        arr[i] = (qc.w, qc.x, qc.y, qc.z)
        prev = qc
    return arr


def unwrap_euler_deg(euls_deg: np.ndarray) -> np.ndarray:
    """Unwrap an (N, 3) Euler-degree array so camera/prop curves never spin 360 degrees across ±180°."""
    return np.degrees(np.unwrap(np.radians(np.asarray(euls_deg, dtype=np.float64)), axis=0))


def segment_closest_dist(a0, a1, b0, b1):
    """Closest distance and witness points between two 3D line segments (a0->a1) and (b0->b1)."""
    u = a1 - a0
    v = b1 - b0
    w = a0 - b0
    a = u.dot(u)
    b = u.dot(v)
    c = v.dot(v)
    d = u.dot(w)
    e = v.dot(w)
    denom = a * c - b * b
    if denom < 1e-8:
        sc = 0.0
        tc = e / c if c > 1e-8 else 0.0
    else:
        sc = (b * e - c * d) / denom
        tc = (a * e - b * d) / denom
    sc = max(0.0, min(1.0, sc))
    tc = max(0.0, min(1.0, tc))
    pa = a0 + u * sc
    pb = b0 + v * tc
    return float((pa - pb).length), pa, pb


def unlock_weapon_wrist(arm, bone_map: Dict[str, str], hand_key: str = "hand_R") -> None:
    """Enable exact weapon-aim `ik_aim` copy rotation on the weapon hand without wrist clamps fighting it."""
    pb = arm.pose.bones[bone_map[hand_key]]
    for c in list(pb.constraints):
        if c.name == "ik_aim":
            c.influence = 1.0
        elif c.name == "wrist_limit":
            c.influence = 0.0


def measure_char_rig(
    char_dict: Dict[str, Any],
    *,
    weapon_hand_key: str = "hand_R",
    weapon_keywords: Tuple[str, ...] = ("katana", "dagger", "sword", "blade", "weapon"),
) -> Dict[str, Any]:
    """Measure exact rest heights, boot sole clearance, limb lengths, and attached weapon axis."""
    import bpy
    from mathutils import Vector

    arm = char_dict["armature"]
    bm = char_dict["bone_map"]
    mw = arm.matrix_world
    bpy.context.view_layer.update()

    def whead(key: str):
        return mw @ arm.data.bones[bm[key]].head_local

    hip_l = whead("upper_leg_L")
    knee_l = whead("lower_leg_L")
    foot_l = whead("foot_L")
    hip_r = whead("upper_leg_R")
    hips_w = whead("hips")
    sh_r = whead("upper_arm_R")
    el_r = whead("lower_arm_R")
    ha_r = whead("hand_R")

    leg_len = float((knee_l - hip_l).length + (foot_l - knee_l).length)
    arm_len = float((el_r - sh_r).length + (ha_r - el_r).length)

    min_z = 999.0
    for ob in char_dict.get("meshes", []):
        if ob.type != "MESH":
            continue
        nm = ob.name.lower()
        if "hair" in nm or any(kw in nm for kw in weapon_keywords):
            continue
        mw_o = ob.matrix_world
        for v in ob.data.vertices:
            wz = (mw_o @ v.co).z
            if wz < min_z:
                min_z = wz
    sole_offset = max(0.0, float(foot_l.z - min_z)) if min_z < 900.0 else 0.0

    wep_obj = next(
        (o for o in char_dict.get("custom_objects", []) if any(kw in o.name.lower() for kw in weapon_keywords)),
        None,
    )
    hand_rest_head = arm.data.bones[bm[weapon_hand_key]].head_local.copy()
    hand_rest_q = arm.data.bones[bm[weapon_hand_key]].matrix_local.to_quaternion()
    grip_local = Vector((0.0, 0.0, 0.0))
    tip_local = Vector((0.0, -0.78, 0.0))
    blade_world_len = 0.78
    if wep_obj is not None and len(wep_obj.data.vertices) > 0:
        pts_arm = [v.co.copy() for v in wep_obj.data.vertices]
        dists = [(p - hand_rest_head).length for p in pts_arm]
        i_far = int(np.argmax(dists))
        i_near = int(np.argmin(dists))
        hilt_pts = [p for p, d in zip(pts_arm, dists) if 0.02 <= d <= 0.14]
        grip_arm = sum(hilt_pts, Vector()) / len(hilt_pts) if hilt_pts else pts_arm[i_near]
        tip_arm = pts_arm[i_far]
        grip_local = hand_rest_q.inverted() @ (grip_arm - hand_rest_head)
        tip_local = hand_rest_q.inverted() @ (tip_arm - hand_rest_head)
        blade_world_len = float(((mw @ tip_arm) - (mw @ grip_arm)).length)

    blade_delta = tip_local - grip_local
    blade_dir_local = blade_delta.normalized() if blade_delta.length > 1e-6 else Vector((0.0, -1.0, 0.0))
    return {
        "hips_rest_z": float(hips_w.z),
        "hip_half_width": float(abs(hip_l.x - hip_r.x) * 0.5),
        "foot_rest_z": float(foot_l.z),
        "sole_offset": sole_offset,
        "leg_len": leg_len,
        "arm_len": arm_len,
        "hand_rest_q": hand_rest_q,
        "weapon_obj": wep_obj,
        "weapon_hand_key": weapon_hand_key,
        "grip_local": grip_local,
        "tip_local": tip_local,
        "blade_world_len": blade_world_len,
        "blade_dir_local": blade_dir_local,
    }


def weapon_world_segment(arm, hand_name: str, meas: Dict[str, Any]):
    """Exact world-space (grip_pt, tip_pt) of the held weapon at the currently evaluated pose."""
    pb = arm.pose.bones[hand_name]
    h_mw = arm.matrix_world @ pb.matrix
    return h_mw @ meas["grip_local"], h_mw @ meas["tip_local"]


def solve_hand_for_weapon(
    arm,
    meas: Dict[str, Any],
    blade_world_dir,
    blade_up_hint,
    desired_clash_pt=None,
    clash_t: float = 0.56,
    fallback_hand_pos=None,
):
    """Compute (hand_world_pos, hand_world_delta_q) aligning a held weapon to `blade_world_dir` & clash point."""
    from mathutils import Quaternion, Vector

    aq = arm.matrix_world.to_quaternion()
    b_dir_w = Vector(blade_world_dir).normalized()
    b_dir_arm = aq.inverted() @ b_dir_w
    up_arm = aq.inverted() @ Vector(blade_up_hint).normalized()

    h_rest_q = meas["hand_rest_q"]
    rest_b_arm = (h_rest_q @ meas["blade_dir_local"].normalized()).normalized()
    q_align = rest_b_arm.rotation_difference(b_dir_arm)

    ref_rest = Vector((0.0, 0.0, 1.0))
    if abs(rest_b_arm.dot(ref_rest)) > 0.90:
        ref_rest = Vector((1.0, 0.0, 0.0))
    r_ortho = (ref_rest - rest_b_arm * ref_rest.dot(rest_b_arm)).normalized()
    cur_ortho = (q_align @ r_ortho).normalized()
    t_ortho = up_arm - b_dir_arm * up_arm.dot(b_dir_arm)
    if t_ortho.length > 0.05:
        t_ortho.normalize()
        ang = math.atan2(
            b_dir_arm.dot(cur_ortho.cross(t_ortho)),
            max(-1.0, min(1.0, cur_ortho.dot(t_ortho))),
        )
        q_align = Quaternion(b_dir_arm, ang * 0.45) @ q_align

    world_delta_q = aq @ q_align @ aq.inverted()
    if desired_clash_pt is not None:
        scale_v = arm.scale
        p_loc = meas["grip_local"].lerp(meas["tip_local"], float(clash_t))
        p_arm_rel = q_align @ (h_rest_q @ p_loc)
        p_w_rel = Vector((p_arm_rel.x * scale_v.x, p_arm_rel.y * scale_v.y, p_arm_rel.z * scale_v.z))
        hand_pos = Vector(desired_clash_pt) - p_w_rel
    else:
        hand_pos = Vector(fallback_hand_pos).copy() if fallback_hand_pos is not None else Vector()
    return hand_pos, world_delta_q


def bake_shape_key_curve(mesh_obj, key_name: str, frames: np.ndarray, values: np.ndarray) -> bool:
    """Safely bake a shape-key curve onto `mesh_obj.data.shape_keys` (NOT onto the ShapeKey itself!)."""
    if mesh_obj is None or not getattr(mesh_obj.data, "shape_keys", None):
        return False
    if key_name not in mesh_obj.data.shape_keys.key_blocks:
        return False
    bake(mesh_obj.data.shape_keys, f'key_blocks["{key_name}"].value', frames, values)
    return True


def bake_keypose_character(
    char_dict: Dict[str, Any],
    meas: Dict[str, Any],
    track: Dict[str, np.ndarray],
    clip,
    *,
    frame_end: int,
    clash_points: Optional[Dict[int, Tuple[Any, float, float]]] = None,
    opp_yaw_arr: Optional[np.ndarray] = None,
    hand_preset_r: str = "grip",
    hand_preset_l: str = "fist",
    anger: float = 0.68,
    toe_pitch_r_arr: Optional[np.ndarray] = None,
    knee_up_r_arr: Optional[np.ndarray] = None,
) -> Tuple[List[Tuple[Any, Any]], Dict[str, Any]]:
    """Bake a smooth per-frame `Clip` track onto a `char_forge` IK rig with weapon-clash locking & QA audit.

    Expected `track` keys (indexed by `clip.f`):
      rx, ry, rz, yaw, pitch, roll, twist,
      f_l_x, f_l_y, f_l_z, f_r_x, f_r_y, f_r_z,
      lh_fwd, lh_right, lh_up, rh_fwd, rh_right, rh_up,
      bd_x, bd_y, bd_z, optional shout.
    """
    import bpy
    from mathutils import Vector

    from engine.char_forge.hand_pose import apply_hand_preset
    from engine.char_forge.ik_rig import place_world

    arm = char_dict["armature"]
    bm = char_dict["bone_map"]
    wep_key = meas.get("weapon_hand_key", "hand_R")
    has_weapon = meas.get("weapon_obj") is not None
    if has_weapon:
        unlock_weapon_wrist(arm, bm, wep_key)
    apply_hand_preset(arm, "R", hand_preset_r)
    apply_hand_preset(arm, "L", hand_preset_l)

    idx0 = np.where((clip.f >= 1) & (clip.f <= frame_end))[0]
    frames = clip.f[idx0].astype(np.float64)
    n = len(frames)

    hips_locs = np.zeros((n, 3))
    hips_quats: List[Any] = []
    spine_quats: List[Any] = []
    chest_quats: List[Any] = []
    neck_quats: List[Any] = []
    head_quats: List[Any] = []
    ik_loc: Dict[str, np.ndarray] = {
        k: np.zeros((n, 3))
        for k in ("IK_foot_L", "IK_foot_R", "POLE_foot_L", "POLE_foot_R", "IK_hand_L", "IK_hand_R", "POLE_hand_L", "POLE_hand_R")
    }
    ik_rot: Dict[str, List[Any]] = {k: [] for k in ("IK_foot_L", "IK_foot_R", "IK_hand_R")}

    pb_hips = arm.pose.bones[bm["hips"]]
    pb_spine = arm.pose.bones[bm["spine"]]
    pb_chest = arm.pose.bones[bm["chest"]]
    pb_neck = arm.pose.bones[bm["neck"]]
    pb_head = arm.pose.bones[bm["head"]]
    pb_shr = arm.pose.bones[bm["upper_arm_R"]]
    pb_shl = arm.pose.bones[bm["upper_arm_L"]]
    pb_hipl = arm.pose.bones[bm["upper_leg_L"]]
    pb_hipr = arm.pose.bones[bm["upper_leg_R"]]
    mw = arm.matrix_world
    aq = mw.to_quaternion()

    def _to_ik_loc(ctrl_name: str, wpos):
        pb = arm.pose.bones[ctrl_name]
        return pb.bone.matrix_local.inverted() @ (mw.inverted() @ wpos)

    def _to_ik_quat(ctrl_name: str, wdelta):
        pb = arm.pose.bones[ctrl_name]
        ad = aq.inverted() @ wdelta @ aq
        rq = pb.bone.matrix_local.to_quaternion()
        return rq.inverted() @ ad @ rq

    clash_map = clash_points or {}
    weapon_segs: List[Tuple[Any, Any]] = []
    min_foot_z = 999.0
    max_leg_ext = 0.0
    max_arm_ext = 0.0
    back_knees = 0

    for k, gi in enumerate(idx0):
        f_int = int(round(clip.f[gi]))
        yaw = float(track["yaw"][gi])
        pitch = float(track["pitch"][gi])
        roll = float(track["roll"][gi])
        twist = float(track["twist"][gi])
        h_pos = Vector((float(track["rx"][gi]), float(track["ry"][gi]), float(track["rz"][gi])))

        hips_w_q = body_frame_q(yaw, pitch * 0.28, roll * 0.35)
        spine_w_q = body_frame_q(yaw + twist * 0.45, pitch * 0.62, roll * 0.72)
        chest_w_q = body_frame_q(yaw + twist * 0.85, pitch * 0.92, roll * 0.95)
        opp_yaw = float(opp_yaw_arr[gi]) if opp_yaw_arr is not None else yaw
        neck_w_q = body_frame_q(yaw * 0.35 + opp_yaw * 0.65, pitch * 0.30 - 4.0, roll * 0.20)
        head_w_q = body_frame_q(opp_yaw, max(-12.0, min(12.0, -pitch * 0.15)), 0.0)

        h_arm_q = set_hips_world(arm, bm["hips"], h_pos, hips_w_q)
        sp_arm_q = world_delta_to_arm_delta(arm, spine_w_q)
        ch_arm_q = world_delta_to_arm_delta(arm, chest_w_q)
        nk_arm_q = world_delta_to_arm_delta(arm, neck_w_q)
        hd_arm_q = world_delta_to_arm_delta(arm, head_w_q)

        pb_spine.rotation_mode = pb_chest.rotation_mode = pb_neck.rotation_mode = pb_head.rotation_mode = "QUATERNION"
        pb_spine.rotation_quaternion = arm_space_delta_to_local(pb_spine, sp_arm_q, h_arm_q)
        pb_chest.rotation_quaternion = arm_space_delta_to_local(pb_chest, ch_arm_q, sp_arm_q)
        pb_neck.rotation_quaternion = arm_space_delta_to_local(pb_neck, nk_arm_q, ch_arm_q)
        pb_head.rotation_quaternion = arm_space_delta_to_local(pb_head, hd_arm_q, nk_arm_q)

        bpy.context.view_layer.update()
        hip_l_w = mw @ pb_hipl.head
        hip_r_w = mw @ pb_hipr.head
        sh_l_w = mw @ pb_shl.head
        sh_r_w = mw @ pb_shr.head

        fl_w = clamp_leg_reach(hip_l_w, Vector((float(track["f_l_x"][gi]), float(track["f_l_y"][gi]), float(track["f_l_z"][gi]))), meas["leg_len"] * 0.965)
        fr_w = clamp_leg_reach(hip_r_w, Vector((float(track["f_r_x"][gi]), float(track["f_r_y"][gi]), float(track["f_r_z"][gi]))), meas["leg_len"] * 0.965)
        fl_w.z = max(meas["foot_rest_z"], fl_w.z)
        fr_w.z = max(meas["foot_rest_z"], fr_w.z)

        up_r = float(knee_up_r_arr[gi]) if knee_up_r_arr is not None else 0.14
        pl_w = compute_knee_pole(hip_l_w, fl_w, yaw, "L", flare_deg=14.0, up_bias=0.14)
        pr_w = compute_knee_pole(hip_r_w, fr_w, yaw, "R", flare_deg=14.0, up_bias=up_r)
        toe_r = float(toe_pitch_r_arr[gi]) if toe_pitch_r_arr is not None else 0.0
        foot_l_rot = body_frame_q(yaw + 14.0, 0.0, 0.0)
        foot_r_rot = body_frame_q(yaw - 14.0, toe_r, 0.0)

        lh_w = local_pt_from_body(h_pos, yaw + twist * 0.6, float(track["lh_fwd"][gi]), float(track["lh_right"][gi]), float(track["lh_up"][gi]))
        lh_w = clamp_arm_reach(sh_l_w, lh_w, meas["arm_len"] * 0.92)
        pole_lh_w = compute_elbow_pole(sh_l_w, lh_w, yaw + twist * 0.6, "L", mode="guard")

        b_dir = Vector((float(track["bd_x"][gi]), float(track["bd_y"][gi]), float(track["bd_z"][gi])))
        if b_dir.length < 1e-4:
            b_dir = dir_from_body(yaw, fwd=0.85, right=0.0, up=0.52)
        b_dir.normalize()

        in_clash = f_int in clash_map
        rh_fallback = local_pt_from_body(h_pos, yaw + twist * 0.7, float(track["rh_fwd"][gi]), float(track["rh_right"][gi]), float(track["rh_up"][gi]))
        if has_weapon:
            c_pt, c_t, c_w = clash_map[f_int] if in_clash else (None, 0.56, 0.0)
            rh_clash, hr_rot = solve_hand_for_weapon(
                arm, meas, b_dir, Vector((0.0, -0.35, 1.0)),
                desired_clash_pt=c_pt, clash_t=c_t, fallback_hand_pos=rh_fallback,
            )
            rh_w = rh_fallback.lerp(rh_clash, c_w) if in_clash else rh_clash
            rh_w = clamp_arm_reach(sh_r_w, rh_w, meas["arm_len"] * (0.985 if (in_clash and c_w > 0.5) else 0.92))
        else:
            rh_w = clamp_arm_reach(sh_r_w, rh_fallback, meas["arm_len"] * 0.92)
            hr_rot = body_frame_q(yaw, 0.0, 0.0)
        elbow_mode = "overhead" if (rh_w.z > sh_r_w.z + 0.14) else ("slash_high" if b_dir.z > 0.55 else "guard")
        pole_rh_w = compute_elbow_pole(sh_r_w, rh_w, yaw + twist * 0.7, "R", mode=elbow_mode)

        place_world(arm, "IK_foot_L", fl_w, foot_l_rot)
        place_world(arm, "IK_foot_R", fr_w, foot_r_rot)
        place_world(arm, "POLE_foot_L", pl_w)
        place_world(arm, "POLE_foot_R", pr_w)
        place_world(arm, "IK_hand_L", lh_w)
        place_world(arm, "POLE_hand_L", pole_lh_w)
        place_world(arm, "IK_hand_R", rh_w, hr_rot)
        place_world(arm, "POLE_hand_R", pole_rh_w)
        bpy.context.view_layer.update()

        for side_s, h_w in (("L", hip_l_w), ("R", hip_r_w)):
            an_w = mw @ arm.pose.bones[bm[f"foot_{side_s}"]].head
            kn_w = mw @ arm.pose.bones[bm[f"lower_leg_{side_s}"]].head
            min_foot_z = min(min_foot_z, float(an_w.z - meas["sole_offset"]))
            max_leg_ext = max(max_leg_ext, float((an_w - h_w).length / meas["leg_len"]))
            chord = an_w - h_w
            proj = h_w + chord * max(0.0, min(1.0, (kn_w - h_w).dot(chord) / max(1e-6, chord.length_squared)))
            knee_bend = kn_w - proj
            if knee_bend.length > 0.04 and knee_bend.normalized().dot(dir_from_body(yaw, 1.0, 0.0, 0.0)) < -0.15:
                back_knees += 1
        max_arm_ext = max(max_arm_ext, float((mw @ arm.pose.bones[bm["hand_R"]].head - sh_r_w).length / meas["arm_len"]))
        weapon_segs.append(weapon_world_segment(arm, bm[wep_key], meas))

        hips_locs[k] = tuple(pb_hips.location)
        hips_quats.append(pb_hips.rotation_quaternion.copy())
        spine_quats.append(pb_spine.rotation_quaternion.copy())
        chest_quats.append(pb_chest.rotation_quaternion.copy())
        neck_quats.append(pb_neck.rotation_quaternion.copy())
        head_quats.append(pb_head.rotation_quaternion.copy())
        for cn, wp in (
            ("IK_foot_L", fl_w), ("IK_foot_R", fr_w), ("POLE_foot_L", pl_w), ("POLE_foot_R", pr_w),
            ("IK_hand_L", lh_w), ("IK_hand_R", rh_w), ("POLE_hand_L", pole_lh_w), ("POLE_hand_R", pole_rh_w),
        ):
            ik_loc[cn][k] = tuple(_to_ik_loc(cn, wp))
        ik_rot["IK_foot_L"].append(_to_ik_quat("IK_foot_L", foot_l_rot))
        ik_rot["IK_foot_R"].append(_to_ik_quat("IK_foot_R", foot_r_rot))
        ik_rot["IK_hand_R"].append(_to_ik_quat("IK_hand_R", hr_rot))

    # Continuous dense per-frame LINEAR keys -> smooth Cycles motion blur with zero ghosting!
    bake(arm, f'pose.bones["{bm["hips"]}"].location', frames, hips_locs)
    for b_nm, qlist in (
        (bm["hips"], hips_quats), (bm["spine"], spine_quats), (bm["chest"], chest_quats),
        (bm["neck"], neck_quats), (bm["head"], head_quats),
    ):
        arm.pose.bones[b_nm].rotation_mode = "QUATERNION"
        bake(arm, f'pose.bones["{b_nm}"].rotation_quaternion', frames, hemisphere_quat_array(qlist))
    for cn, arr in ik_loc.items():
        bake(arm, f'pose.bones["{cn}"].location', frames, arr)
    for cn, qlist in ik_rot.items():
        arm.pose.bones[cn].rotation_mode = "QUATERNION"
        bake(arm, f'pose.bones["{cn}"].rotation_quaternion', frames, hemisphere_quat_array(qlist))

    face = next((m for m in char_dict.get("meshes", []) if "face" in m.name.lower()), None)
    if face is not None and getattr(face.data, "shape_keys", None):
        kbs = face.data.shape_keys.key_blocks
        for name, val in (("Face_Blendshape.Fcl_BRW_Angry", anger), ("Face_Blendshape.Fcl_EYE_Angry", anger * 0.55)):
            if name in kbs:
                kbs[name].value = float(val)
        if "shout" in track:
            bake_shape_key_curve(face, "Face_Blendshape.Fcl_MTH_A", frames, track["shout"][idx0])

    return weapon_segs, {
        "min_sole_z": round(min_foot_z, 4),
        "max_leg_ext": round(max_leg_ext, 3),
        "max_arm_ext": round(max_arm_ext, 3),
        "back_knee_frames": back_knees,
    }
