"""Hand/foot IK v4 — Universal Biomechanical Rig with real axis-derived IK limits & symmetric pole calibration."""
from __future__ import annotations

import math
import bpy
from mathutils import Quaternion, Vector

LIMBS = {  # control: (upper, lower, end, rest pole offset in armature space; -Y is forward)
    f"{kind}_{s}": (f"{u}_{s}", f"{l}_{s}", f"{e}_{s}", off)
    for s in "LR" for kind, u, l, e, off in (
        ("hand", "upper_arm", "lower_arm", "hand", (0.0, 0.44, -0.22)),
        ("foot", "upper_leg", "lower_leg", "foot", (0.0, -0.58, 0.0)),
    )
}


def _find_signed_local_axis(bone: bpy.types.Bone, target_arm_dir: Vector) -> tuple[str, float]:
    """Return ('x'|'y'|'z', +1.0|-1.0) for the bone-local axis best aligned with `target_arm_dir`."""
    m = bone.matrix_local.to_3x3().normalized()
    tgt = target_arm_dir.normalized()
    best_ax, best_sgn, best_dot = "x", 1.0, -1.0
    for i, nm in enumerate(("x", "y", "z")):
        d = m.col[i].normalized().dot(tgt)
        if abs(d) > best_dot:
            best_dot = abs(d)
            best_ax = nm
            best_sgn = 1.0 if d >= 0.0 else -1.0
    return best_ax, best_sgn


def _find_hinge_axis_and_sign(bone: bpy.types.Bone, bend_toward_arm: Vector) -> tuple[str, float]:
    """Find which bone-local X/Z axis rotates the bone's +Y direction toward `bend_toward_arm`."""
    m = bone.matrix_local.to_3x3().normalized()
    by = m.col[1].normalized()
    want = bend_toward_arm.normalized()
    best_ax, best_sgn, best_score = "x", 1.0, -2.0
    for i, nm in ((0, "x"), (2, "z")):
        ax_w = m.col[i].normalized()
        for sgn in (1.0, -1.0):
            q = Quaternion(ax_w, sgn * 0.6)
            score = (q @ by).dot(want)
            if score > best_score:
                best_score = score
                best_ax = nm
                best_sgn = sgn
    return best_ax, best_sgn


def _apply_anatomical_ik_limits(arm: bpy.types.Object, bone_map: dict) -> None:
    """Attach axis-verified Blender IK limits on elbows, knees, shoulders & hips (works on ANY rig orientation!)."""
    bones, pose = arm.data.bones, arm.pose.bones
    fwd = Vector((0.0, -1.0, 0.0))
    back = Vector((0.0, 1.0, 0.0))
    up = Vector((0.0, 0.0, 1.0))

    for side in "LR":
        # --- ELBOW: strict 1-DOF hinge flexing forward (-Y), ZERO backward hyperextension! ---
        pb_la = pose[bone_map[f"lower_arm_{side}"]]
        b_la = bones[bone_map[f"lower_arm_{side}"]]
        h_ax, h_sgn = _find_hinge_axis_and_sign(b_la, fwd)
        pb_la.use_ik_limit_x = pb_la.use_ik_limit_y = pb_la.use_ik_limit_z = True
        for ax in ("x", "y", "z"):
            if ax == h_ax:
                if h_sgn > 0:
                    setattr(pb_la, f"ik_min_{ax}", math.radians(0.0))
                    setattr(pb_la, f"ik_max_{ax}", math.radians(142.0))
                else:
                    setattr(pb_la, f"ik_min_{ax}", math.radians(-142.0))
                    setattr(pb_la, f"ik_max_{ax}", math.radians(0.0))
                setattr(pb_la, f"ik_stiffness_{ax}", 0.0)
            else:
                # Tight ±10° tolerance prevents elbow snapping sideways/inside-out while allowing natural carry angle
                setattr(pb_la, f"ik_min_{ax}", math.radians(-10.0))
                setattr(pb_la, f"ik_max_{ax}", math.radians(10.0))
                setattr(pb_la, f"ik_stiffness_{ax}", 0.90)

        # --- SHOULDER: anatomical cone + gentle twist cap so arms NEVER flip upside down over ears! ---
        pb_ua = pose[bone_map[f"upper_arm_{side}"]]
        b_ua = bones[bone_map[f"upper_arm_{side}"]]
        sw_fwd_ax, sw_fwd_sgn = _find_hinge_axis_and_sign(b_ua, fwd)
        sw_up_ax, _ = _find_hinge_axis_and_sign(b_ua, up)
        pb_ua.use_ik_limit_x = pb_ua.use_ik_limit_y = pb_ua.use_ik_limit_z = True
        pb_ua.ik_min_y, pb_ua.ik_max_y = math.radians(-78.0), math.radians(78.0)
        pb_ua.ik_stiffness_y = 0.25
        for ax in ("x", "z"):
            if ax == sw_fwd_ax:
                if sw_fwd_sgn > 0:
                    setattr(pb_ua, f"ik_min_{ax}", math.radians(-62.0))   # reach behind back
                    setattr(pb_ua, f"ik_max_{ax}", math.radians(135.0))   # reach across front
                else:
                    setattr(pb_ua, f"ik_min_{ax}", math.radians(-135.0))
                    setattr(pb_ua, f"ik_max_{ax}", math.radians(62.0))
                setattr(pb_ua, f"ik_stiffness_{ax}", 0.04)
            elif ax == sw_up_ax:
                # Prevent wild hyper-elevation unless target actually demands overhead reach
                setattr(pb_ua, f"ik_min_{ax}", math.radians(-115.0))
                setattr(pb_ua, f"ik_max_{ax}", math.radians(115.0))
                setattr(pb_ua, f"ik_stiffness_{ax}", 0.08)

        # --- KNEE: strict 1-DOF hinge flexing backward (+Y), ZERO flamingo hyperextension! ---
        pb_ll = pose[bone_map[f"lower_leg_{side}"]]
        b_ll = bones[bone_map[f"lower_leg_{side}"]]
        kh_ax, kh_sgn = _find_hinge_axis_and_sign(b_ll, back)
        pb_ll.use_ik_limit_x = pb_ll.use_ik_limit_y = pb_ll.use_ik_limit_z = True
        for ax in ("x", "y", "z"):
            if ax == kh_ax:
                if kh_sgn > 0:
                    setattr(pb_ll, f"ik_min_{ax}", math.radians(0.0))
                    setattr(pb_ll, f"ik_max_{ax}", math.radians(145.0))
                else:
                    setattr(pb_ll, f"ik_min_{ax}", math.radians(-145.0))
                    setattr(pb_ll, f"ik_max_{ax}", math.radians(0.0))
                setattr(pb_ll, f"ik_stiffness_{ax}", 0.0)
            else:
                setattr(pb_ll, f"ik_min_{ax}", math.radians(-6.0))
                setattr(pb_ll, f"ik_max_{ax}", math.radians(6.0))
                setattr(pb_ll, f"ik_stiffness_{ax}", 0.95)

        # --- HIP: athletic range supporting deep slides & high kicks without twisting backwards! ---
        pb_ul = pose[bone_map[f"upper_leg_{side}"]]
        b_ul = bones[bone_map[f"upper_leg_{side}"]]
        hf_ax, hf_sgn = _find_hinge_axis_and_sign(b_ul, fwd)
        pb_ul.use_ik_limit_x = pb_ul.use_ik_limit_y = pb_ul.use_ik_limit_z = True
        pb_ul.ik_min_y, pb_ul.ik_max_y = math.radians(-48.0), math.radians(48.0)
        pb_ul.ik_stiffness_y = 0.20
        for ax in ("x", "z"):
            if ax == hf_ax:
                if hf_sgn > 0:
                    setattr(pb_ul, f"ik_min_{ax}", math.radians(-52.0))   # kick back
                    setattr(pb_ul, f"ik_max_{ax}", math.radians(132.0))   # high kick / tuck
                else:
                    setattr(pb_ul, f"ik_min_{ax}", math.radians(-132.0))
                    setattr(pb_ul, f"ik_max_{ax}", math.radians(52.0))
                setattr(pb_ul, f"ik_stiffness_{ax}", 0.0)
            else:
                setattr(pb_ul, f"ik_min_{ax}", math.radians(-85.0))
                setattr(pb_ul, f"ik_max_{ax}", math.radians(85.0))
                setattr(pb_ul, f"ik_stiffness_{ax}", 0.06)


def _pole_angle_analytic(upper: bpy.types.Bone, pole_head: Vector) -> float:
    u_dir = upper.tail_local - upper.head_local
    if u_dir.length < 1e-6:
        return 0.0
    u_dir.normalize()
    to_pole = pole_head - upper.head_local
    proj = to_pole - u_dir * to_pole.dot(u_dir)
    if proj.length < 1e-5:
        return 0.0
    proj.normalize()
    bx = upper.matrix_local.to_3x3().col[0].normalized()
    bx = bx - u_dir * bx.dot(u_dir)
    if bx.length < 1e-5:
        return 0.0
    bx.normalize()
    return math.atan2(u_dir.dot(bx.cross(proj)), max(-1.0, min(1.0, bx.dot(proj))))


def _verify_and_calibrate_pole_angle(
    arm: bpy.types.Object,
    up_name: str,
    low_name: str,
    target_name: str,
    pole_name: str,
    ik_con: bpy.types.Constraint,
) -> float:
    """Live-test pole angles using a clear non-collinear bend pose (eliminates L/R asymmetric flip!)."""
    pb_tgt = arm.pose.bones[target_name]
    pb_pol = arm.pose.bones[pole_name]
    u_rest = arm.data.bones[up_name].head_local.copy()
    e_rest = pb_tgt.bone.head_local.copy()
    pole_rest = pb_pol.bone.head_local.copy()

    saved_loc = pb_tgt.location.copy()
    saved_pol = pb_pol.location.copy()
    # Slight clean bend target toward forward/down for arms or forward for legs (never collinear!)
    is_arm = "arm" in low_name.lower()
    bend_tgt = u_rest.lerp(e_rest, 0.72) + (Vector((0.0, -0.06, -0.04)) if is_arm else Vector((0.0, 0.02, 0.0)))
    pb_tgt.location = pb_tgt.bone.matrix_local.inverted() @ bend_tgt
    pb_pol.location = Vector((0.0, 0.0, 0.0))

    base_a = ik_con.pole_angle
    want_dir = pole_rest - u_rest.lerp(bend_tgt, 0.5)
    if want_dir.length < 1e-5:
        pb_tgt.location = saved_loc
        pb_pol.location = saved_pol
        return base_a
    want_dir.normalize()

    best_a, best_score = base_a, -2.0
    # Dense 10-degree sweep ensures global optimum even when glTF bone roll differs between L & R!
    for deg in range(-180, 180, 10):
        ang = math.radians(deg)
        ik_con.pole_angle = ang
        bpy.context.view_layer.update()
        mid_now = arm.pose.bones[low_name].head
        chord = bend_tgt - u_rest
        proj_mid = u_rest + chord * max(0.0, min(1.0, (mid_now - u_rest).dot(chord) / max(1e-6, chord.length_squared)))
        bend_vec = mid_now - proj_mid
        if bend_vec.length < 1e-4:
            continue
        score = bend_vec.normalized().dot(want_dir)
        if score > best_score:
            best_score, best_a = score, ang

    # Fine 2-degree polish around optimum
    for d in (-8, -6, -4, -2, 2, 4, 6, 8):
        ang = best_a + math.radians(d)
        ik_con.pole_angle = ang
        bpy.context.view_layer.update()
        mid_now = arm.pose.bones[low_name].head
        chord = bend_tgt - u_rest
        proj_mid = u_rest + chord * max(0.0, min(1.0, (mid_now - u_rest).dot(chord) / max(1e-6, chord.length_squared)))
        bend_vec = mid_now - proj_mid
        if bend_vec.length < 1e-4:
            continue
        score = bend_vec.normalized().dot(want_dir)
        if score > best_score:
            best_score, best_a = score, ang

    ik_con.pole_angle = best_a
    pb_tgt.location = saved_loc
    pb_pol.location = saved_pol
    bpy.context.view_layer.update()
    return best_a


def solve_safe_elbow_pole(
    arm: bpy.types.Object,
    side: str,
    hand_arm: Vector,
    chest_yaw_rad: float,
    pole_mode: str = "natural",
) -> Vector:
    """Singularity-proof elbow pole solver orthogonal to (shoulder -> hand), strictly keeping elbows anatomical!"""
    sh = arm.pose.bones[f"J_Bip_{side}_UpperArm"].head.copy() if f"J_Bip_{side}_UpperArm" in arm.pose.bones else Vector()
    sgn = 1.0 if side == "L" else -1.0
    from mathutils import Matrix
    rot_m = Matrix.Rotation(chest_yaw_rad, 3, "Z")

    if pole_mode == "overhead":
        pref = rot_m @ Vector((sgn * 0.36, 0.24, 0.08))
    elif pole_mode == "crossed":
        pref = rot_m @ Vector((sgn * 0.32, -0.14, -0.26))
    elif pole_mode == "hook":
        # Outward & CLEARLY BELOW shoulder (-0.18 Z) — NEVER lifts elbow above ear!
        pref = rot_m @ Vector((sgn * 0.44, 0.18, -0.18))
    elif pole_mode == "point":
        pref = rot_m @ Vector((sgn * 0.24, 0.36, -0.34))
    elif pole_mode == "run":
        pref = rot_m @ Vector((sgn * 0.24, 0.38, -0.44))
    elif pole_mode == "rear_recoil":
        pref = rot_m @ Vector((sgn * 0.34, 0.08, -0.42))
    elif pole_mode == "slide_brace":
        pref = rot_m @ Vector((sgn * 0.28, 0.30, -0.34))
    else:
        dz_hand = hand_arm.z - sh.z
        out_lat = 0.30 + 0.06 * max(0.0, min(1.0, dz_hand / 0.25))
        down_z = -0.38 if dz_hand < 0.14 else -0.26
        back_y = 0.26 if hand_arm.y > sh.y + 0.02 else 0.40
        pref = rot_m @ Vector((sgn * out_lat, back_y, down_z))

    # Project preferred pole orthogonally away from (shoulder -> hand) so short folded arms NEVER shoot upward!
    arm_vec = hand_arm - sh
    if arm_vec.length > 0.02:
        u = arm_vec.normalized()
        perp = pref - u * pref.dot(u)
        if perp.length < 0.10:
            # Degenerate collinearity fallback: point strictly down & outward
            perp = rot_m @ Vector((sgn * 0.32, 0.22, -0.36))
            perp = perp - u * perp.dot(u)
        pref = perp.normalized() * 0.46

    pole_pos = sh + pref
    # Hard ceiling guard: unless explicitly `"overhead"`, elbow pole NEVER sits above shoulder height!
    if pole_mode != "overhead":
        pole_pos.z = min(pole_pos.z, sh.z - 0.08)
    return pole_pos


def add_ik_rig(arm: bpy.types.Object, bone_map: dict) -> list[str]:
    """Attach v4 biomechanical 2-bone IK: symmetric poles + real IK joint limits + straight wrists + twist splits."""
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    for ctl, (up, low, end, off) in LIMBS.items():
        u, l, e = (eb[bone_map[k]] for k in (up, low, end))
        u.tail, l.tail = l.head.copy(), e.head.copy()
        if ctl.startswith("hand"):
            axis = (e.head - l.head).normalized()
            for b in (e, eb.get(f"J_Roll_{ctl[-1]}_LowerArm")):
                if b:
                    b.tail = b.head + axis * 0.07
                    b.align_roll(Vector((0.0, 0.0, 1.0)))
        else:
            if abs(l.head.y - u.head.y) < 0.008 and abs(l.head.y - e.head.y) < 0.008:
                l.head.y -= 0.012
                u.tail = l.head.copy()
        for name, head in ((f"IK_{ctl}", e.head), (f"POLE_{ctl}", l.head + Vector(off))):
            c = eb.new(name)
            c.head = head.copy()
            c.tail = head + Vector((0.0, 0.0, 0.06))
            c.use_deform = False
            if name.startswith("IK_"):
                c.matrix = e.matrix.copy()
        if ctl.startswith("hand"):
            sh = bone_map[f"shoulder_{ctl[-1]}"]
            eb[sh].tail = u.head.copy()
    bpy.ops.object.mode_set(mode="OBJECT")

    # Apply anatomical IK limits first, then calibrate symmetric pole angles!
    _apply_anatomical_ik_limits(arm, bone_map)

    bones, pose = arm.data.bones, arm.pose.bones
    for ctl, (up, low, end, _) in LIMBS.items():
        target, pole = f"IK_{ctl}", f"POLE_{ctl}"
        pb_t, pb_p = pose[target], pose[pole]
        pb_t.rotation_mode = "QUATERNION"
        pb_p.rotation_mode = "QUATERNION"

        ik = pose[bone_map[low]].constraints.new("IK")
        ik.target, ik.subtarget = arm, target
        ik.chain_count = 2
        ik.use_stretch = False
        ik.use_tail = True
        ik.pole_target, ik.pole_subtarget = arm, pole
        ik.pole_angle = _pole_angle_analytic(bones[bone_map[up]], bones[pole].head_local)
        _verify_and_calibrate_pole_angle(arm, bone_map[up], bone_map[low], target, pole, ik)

        rot = pose[bone_map[end]].constraints.new("COPY_ROTATION")
        rot.name = "ik_aim"
        rot.target, rot.subtarget = arm, target
        rot.mix_mode = "REPLACE"
        rot.target_space = rot.owner_space = "POSE"

        if ctl.startswith("hand"):
            rot.influence = 0.0
            pb_end = pose[bone_map[end]]
            lim = pb_end.constraints.new("LIMIT_ROTATION")
            lim.name = "wrist_limit"
            lim.owner_space = "LOCAL"
            lim.use_limit_x = lim.use_limit_y = lim.use_limit_z = True
            lim.min_x, lim.max_x = math.radians(-38), math.radians(38)
            lim.min_y, lim.max_y = math.radians(-65), math.radians(65)
            lim.min_z, lim.max_z = math.radians(-26), math.radians(26)

            sh_name = bone_map[f"shoulder_{ctl[-1]}"]
            lift = pose[sh_name].constraints.new("DAMPED_TRACK")
            lift.target, lift.subtarget = arm, target
            drv = lift.driver_add("influence").driver
            var = drv.variables.new()
            var.name, var.type = "h", "TRANSFORMS"
            t = var.targets[0]
            t.id, t.bone_target = arm, target
            t.transform_type, t.transform_space = "LOC_Z", "WORLD_SPACE"
            height = (arm.matrix_world @ bones[sh_name].tail_local).z
            drv.expression = f"min(0.24, max(0.0, (h - {height:.4f}) * 0.55))"
        else:
            rot.influence = 1.0

    # Dual twist split: forearm roll + upper-arm helper roll (if present) prevent candy-wrapper sleeve collapse!
    for side in "LR":
        roll_l = pose.get(f"J_Roll_{side}_LowerArm")
        if roll_l:
            roll_l.rotation_mode = "XYZ"
            drv = roll_l.driver_add("rotation_euler", 1).driver
            var = drv.variables.new()
            var.name, var.type = "a", "TRANSFORMS"
            t = var.targets[0]
            t.id, t.bone_target = arm, bone_map[f"hand_{side}"]
            t.transform_type, t.rotation_mode, t.transform_space = "ROT_Y", "SWING_TWIST_Y", "LOCAL_SPACE"
            drv.expression = "0.5 * a"
        roll_u = pose.get(f"J_Roll_{side}_UpperArm")
        if roll_u:
            roll_u.rotation_mode = "XYZ"
            drv = roll_u.driver_add("rotation_euler", 1).driver
            var = drv.variables.new()
            var.name, var.type = "a", "TRANSFORMS"
            t = var.targets[0]
            t.id, t.bone_target = arm, bone_map[f"upper_arm_{side}"]
            t.transform_type, t.rotation_mode, t.transform_space = "ROT_Y", "SWING_TWIST_Y", "LOCAL_SPACE"
            drv.expression = "-0.45 * a"
    return [f"IK_{c}" for c in LIMBS]


def place(arm: bpy.types.Object, control: str, position: Vector, rotation_delta_arm: Quaternion | None = None) -> None:
    pb = arm.pose.bones[control]
    pb.location = pb.bone.matrix_local.inverted() @ Vector(position)
    if rotation_delta_arm is not None:
        pb.rotation_mode = "QUATERNION"
        rest_q = pb.bone.matrix_local.to_quaternion()
        pb.rotation_quaternion = rest_q.inverted() @ rotation_delta_arm @ rest_q


def place_world(
    arm: bpy.types.Object,
    control: str,
    world_pos: Vector,
    world_rot_delta: Quaternion | None = None,
) -> None:
    arm_pos = arm.matrix_world.inverted() @ Vector(world_pos)
    arm_q = None
    if world_rot_delta is not None:
        a_q = arm.matrix_world.to_quaternion()
        arm_q = a_q.inverted() @ world_rot_delta @ a_q
    place(arm, control, arm_pos, arm_q)
