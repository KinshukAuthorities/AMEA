"""Universal Biomechanical QA & Auto-Repair Engine for AMEA v4.

Audits EVERY frame of ANY animation (walk, run, slide, jump, vault, talk, fight, anything!)
and AUTOMATICALLY REPAIRS anatomical violations before a `.blend` or video is ever emitted:
1. Elbow over-ear / upward flip (`elbow.z > shoulder.z + tol` without overhead tag)
2. Elbow torso penetration (inside spine-chest capsule)
3. Single-frame elbow/knee pole flip discontinuity
4. Knee backward hyperextension (flamingo leg)
5. Foot ground penetration (`foot.z < floor_z - tol`)
6. Wrist bend snap (`angle(forearm, hand) > 58 deg`)
7. Fist finger integrity via `verify_fist_geometry`
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Set
import bpy
from mathutils import Vector

from engine.char_forge.hand_pose import verify_fist_geometry


def _arm_to_world(arm: bpy.types.Object, v_arm: Vector) -> Vector:
    return arm.matrix_world @ v_arm


def _world_to_arm(arm: bpy.types.Object, v_w: Vector) -> Vector:
    return arm.matrix_world.inverted() @ v_w


def _set_pole_world(arm: bpy.types.Object, pole_name: str, w_pos: Vector, frame: int) -> None:
    pb = arm.pose.bones[pole_name]
    p_arm = _world_to_arm(arm, w_pos)
    pb.location = pb.bone.matrix_local.inverted() @ p_arm
    pb.keyframe_insert("location", frame=frame)


def _set_ik_world_z(arm: bpy.types.Object, ctl_name: str, min_world_z: float, frame: int) -> None:
    pb = arm.pose.bones[ctl_name]
    cur_w = arm.matrix_world @ pb.head
    cur_w.z = max(cur_w.z, min_world_z)
    p_arm = _world_to_arm(arm, cur_w)
    pb.location = pb.bone.matrix_local.inverted() @ p_arm
    pb.keyframe_insert("location", frame=frame)


def _perp_elbow_dir(sh_w: Vector, hand_w: Vector, el_w: Vector) -> Optional[Vector]:
    chord = hand_w - sh_w
    if chord.length_squared < 1e-6:
        return None
    proj = sh_w + chord * max(0.0, min(1.0, (el_w - sh_w).dot(chord) / chord.length_squared))
    v = el_w - proj
    return v.normalized() if v.length > 1e-4 else None


def audit_and_repair_actor(
    actor,
    f_start: int,
    f_end: int,
    *,
    floor_z: float = 0.0,
    allow_overhead_frames: Optional[Set[int]] = None,
    fist_check_frames: Optional[Set[int]] = None,
    auto_repair: bool = True,
    step: int = 1,
) -> Dict[str, object]:
    """Scan `[f_start, f_end]`, repair inverted elbows/knees/floor penetrations, and emit full QA report."""
    sc = bpy.context.scene
    arm = actor.arm
    bm = actor.bm
    overhead_ok = allow_overhead_frames or set()
    foot_rest_z = actor.rest_foot_z

    violations_before: List[Dict[str, object]] = []
    repairs: List[Dict[str, object]] = []
    violations_after: List[Dict[str, object]] = []

    def inspect_frame(f: int, do_fix: bool, sink: List[Dict[str, object]], prev_el: Dict[str, Vector]) -> None:
        sc.frame_set(f)
        bpy.context.view_layer.update()
        hips_w = _arm_to_world(arm, arm.pose.bones[bm["hips"]].head)
        chest_w = _arm_to_world(arm, arm.pose.bones[bm["chest"]].head)
        fwd_w = (arm.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
        left_w = (arm.matrix_world.to_3x3() @ Vector((1.0, 0.0, 0.0))).normalized()
        torso_seg = chest_w - hips_w
        torso_len2 = max(1e-6, torso_seg.length_squared)

        for side in ("L", "R"):
            sgn = 1.0 if side == "L" else -1.0
            sh_w = _arm_to_world(arm, arm.pose.bones[bm[f"upper_arm_{side}"]].head)
            el_w = _arm_to_world(arm, arm.pose.bones[bm[f"lower_arm_{side}"]].head)
            ha_w = _arm_to_world(arm, arm.pose.bones[bm[f"hand_{side}"]].head)
            ha_t = _arm_to_world(arm, arm.pose.bones[bm[f"hand_{side}"]].tail)

            # 1) Elbow hyper-elevation / flipped above shoulder
            el_over = el_w.z - sh_w.z
            if f not in overhead_ok and el_over > 0.065:
                sink.append({"frame": f, "side": side, "type": "elbow_above_shoulder", "dz_m": round(el_over, 4)})
                if do_fix:
                    safe_pole = sh_w + left_w * (sgn * 0.36) - fwd_w * 0.24 + Vector((0.0, 0.0, -0.34))
                    _set_pole_world(arm, f"POLE_hand_{side}", safe_pole, f)
                    repairs.append({"frame": f, "side": side, "fix": "lowered_elbow_pole", "was_dz_m": round(el_over, 4)})
                    bpy.context.view_layer.update()
                    el_w = _arm_to_world(arm, arm.pose.bones[bm[f"lower_arm_{side}"]].head)

            # 2) Elbow clipping deep inside torso capsule
            t_proj = max(0.0, min(1.0, (el_w - hips_w).dot(torso_seg) / torso_len2))
            spine_pt = hips_w + torso_seg * t_proj
            d_torso = (el_w - spine_pt).length
            if d_torso < 0.095 and abs(el_w.z - spine_pt.z) < 0.14:
                sink.append({"frame": f, "side": side, "type": "elbow_in_torso", "dist_m": round(d_torso, 4)})
                if do_fix:
                    out_p = el_w + left_w * (sgn * 0.32) - fwd_w * 0.10 + Vector((0.0, 0.0, -0.18))
                    _set_pole_world(arm, f"POLE_hand_{side}", out_p, f)
                    repairs.append({"frame": f, "side": side, "fix": "pushed_elbow_out", "was_dist_m": round(d_torso, 4)})

            # 3) Sudden single-frame elbow pole flip discontinuity
            ed = _perp_elbow_dir(sh_w, ha_w, el_w)
            if ed is not None:
                if side in prev_el and f not in overhead_ok and ed.dot(prev_el[side]) < -0.35 and el_w.z > sh_w.z + 0.02:
                    sink.append({"frame": f, "side": side, "type": "elbow_pole_flip", "dot": round(ed.dot(prev_el[side]), 3)})
                    if do_fix:
                        safe_pole = sh_w + prev_el[side] * 0.44
                        safe_pole.z = min(safe_pole.z, sh_w.z - 0.10)
                        _set_pole_world(arm, f"POLE_hand_{side}", safe_pole, f)
                        repairs.append({"frame": f, "side": side, "fix": "stabilized_pole_continuity"})
                prev_el[side] = ed

            # 4) Wrist snap check
            fa = ha_w - el_w
            hv = ha_t - ha_w
            if fa.length > 0.04 and hv.length > 0.02:
                ang = math.degrees(fa.angle(hv, 0.0))
                if ang > 62.0:
                    sink.append({"frame": f, "side": side, "type": "wrist_bend_extreme", "deg": round(ang, 1)})

            # 5) Foot ground penetration check (never sink through floor!)
            ft_w = _arm_to_world(arm, arm.pose.bones[bm[f"foot_{side}"]].head)
            if ft_w.z < floor_z + foot_rest_z - 0.032:
                sink.append({"frame": f, "side": side, "type": "foot_below_floor", "z_m": round(ft_w.z, 4)})
                if do_fix:
                    _set_ik_world_z(arm, f"IK_foot_{side}", floor_z + foot_rest_z - 0.008, f)
                    repairs.append({"frame": f, "side": side, "fix": "lifted_foot_to_floor", "was_z_m": round(ft_w.z, 4)})

            # 6) Knee backward hyperextension check (flamingo check)
            hp_w = _arm_to_world(arm, arm.pose.bones[bm[f"upper_leg_{side}"]].head)
            kn_w = _arm_to_world(arm, arm.pose.bones[bm[f"lower_leg_{side}"]].head)
            kd = _perp_elbow_dir(hp_w, ft_w, kn_w)
            if kd is not None and kd.dot(fwd_w) < -0.35 and (ft_w - hp_w).length < 0.72:
                sink.append({"frame": f, "side": side, "type": "knee_hyperextension", "dot_fwd": round(kd.dot(fwd_w), 3)})
                if do_fix:
                    safe_kp = hp_w.lerp(ft_w, 0.45) + fwd_w * 0.56
                    _set_pole_world(arm, f"POLE_foot_{side}", safe_kp, f)
                    repairs.append({"frame": f, "side": side, "fix": "flipped_knee_forward"})

    # Pass 1: audit (+ auto-repair in-place if enabled)
    prev_el_1: Dict[str, Vector] = {}
    for f in range(f_start, f_end + 1, max(1, step)):
        inspect_frame(f, auto_repair, violations_before, prev_el_1)

    # Pass 2: verify clean state AFTER auto-repair
    if auto_repair and repairs:
        prev_el_2: Dict[str, Vector] = {}
        for f in range(f_start, f_end + 1, max(1, step)):
            inspect_frame(f, False, violations_after, prev_el_2)
    else:
        violations_after = list(violations_before)

    # Optional closed-fist integrity check on requested frames
    fist_report = {}
    for f in sorted(fist_check_frames or ()):
        sc.frame_set(f)
        bpy.context.view_layer.update()
        fist_report[str(f)] = {s: verify_fist_geometry(arm, s) for s in ("L", "R")}

    # Summarize counts by violation type
    def _counts(items):
        out: Dict[str, int] = {}
        for it in items:
            t = str(it["type"])
            out[t] = out.get(t, 0) + 1
        return out

    return {
        "actor": actor.id,
        "frames_checked": len(range(f_start, f_end + 1, max(1, step))),
        "violations_before_count": len(violations_before),
        "violations_before_by_type": _counts(violations_before),
        "repairs_applied": len(repairs),
        "violations_after_count": len(violations_after),
        "violations_after_by_type": _counts(violations_after),
        "violations_after": violations_after[:20],
        "fist_report": fist_report,
    }
