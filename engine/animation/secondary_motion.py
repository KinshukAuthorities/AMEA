"""Velocity-reactive Verlet spring motion for loose anime bone chains (hair, tails, ribbons, scarves)."""
from __future__ import annotations

import bpy
from mathutils import Quaternion, Vector


def bake_springs(
    arm: bpy.types.Object,
    start: int,
    end: int,
    match: str = "Hair",
    stiffness: float = 0.30,
    damping: float = 0.62,
    gravity: float = 0.011,
    limit: float = 0.34,
    whip_gain: float = 0.65,
    air_drag: float = 0.28,
) -> int:
    """Bake damped Verlet secondary motion with TRUE aerodynamic drag (hair sweeps cleanly back when running!)."""
    bones = [b for b in arm.pose.bones if b.name.startswith("J_Sec") and match in b.name]
    if not bones:
        return 0
    bones.sort(key=lambda b: len(b.parent_recursive))
    names = {b.name for b in bones}
    scene = bpy.context.scene
    for b in bones:
        b.rotation_mode = "QUATERNION"

    # Detect physical strand axis (+Y or -Y local) per bone!
    # VRoid/VRM glTF imports orient J_Sec_Hair bone tails UP toward the scalp while the
    # physical strand descends along -Y toward children; using tail blindly inverted gravity & drag!
    strand_axis: dict[str, Vector] = {}
    for b in bones:
        bl = b.bone
        tail_v = bl.tail_local - bl.head_local
        if b.children:
            flow_v = b.children[0].bone.head_local - bl.head_local
        elif b.parent is not None:
            flow_v = bl.head_local - b.parent.bone.head_local
        else:
            flow_v = tail_v
        strand_axis[b.name] = Vector((0.0, -1.0, 0.0)) if (flow_v.length > 1e-6 and flow_v.dot(tail_v) < 0.0) else Vector((0.0, 1.0, 0.0))

    tip_now: dict[str, Vector] = {}
    tip_prev: dict[str, Vector] = {}
    goal_prev: dict[str, Vector] = {}
    q_prev: dict[str, Quaternion] = {}
    head_prev: dict[str, Vector] = {}

    for frame in range(start, end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        solved = {}
        for pb in bones:
            parent = pb.parent
            if parent is None:
                continue
            base = solved.get(parent.name) if parent.name in names else (arm.matrix_world @ parent.matrix)
            m = base @ parent.bone.matrix_local.inverted() @ pb.bone.matrix_local
            head = m.translation
            length = max(0.01, pb.bone.length)
            ax = strand_axis[pb.name]
            goal = m @ (ax * length)

            if pb.name not in tip_now:
                tip_now[pb.name] = goal.copy()
                tip_prev[pb.name] = goal.copy()
                goal_prev[pb.name] = goal.copy()
                head_prev[pb.name] = head.copy()

            # True aerodynamic drag opposite horizontal travel velocity sweeps physical hair tips CLEANLY BACK!
            h_vel = head - head_prev[pb.name]
            head_prev[pb.name] = head.copy()
            h_vel_xy = Vector((h_vel.x, h_vel.y, 0.0))
            drag_force = -h_vel_xy * air_drag
            # Cap drag magnitude so sudden teleports never snap hair stiffly horizontal
            if drag_force.length > 0.032:
                drag_force = drag_force.normalized() * 0.032

            g_vel = goal - goal_prev[pb.name]
            goal_prev[pb.name] = goal.copy()
            vel = (tip_now[pb.name] - tip_prev[pb.name]) * damping - g_vel * (whip_gain * 0.12)
            nxt = tip_now[pb.name] + vel + (goal - tip_now[pb.name]) * stiffness + Vector((0.0, 0.0, -gravity)) + drag_force
            delta = nxt - head
            if delta.length < 1e-6:
                delta = goal - head
            tip = head + delta.normalized() * length

            local_dir = (m.inverted() @ tip).normalized()
            turn = ax.rotation_difference(local_dir)
            if turn.angle > limit:
                turn = Quaternion(turn.axis, limit)
                tip = head + ((m @ turn.to_matrix().to_4x4()) @ (ax * length) - head)

            if pb.name in q_prev and turn.dot(q_prev[pb.name]) < 0.0:
                turn.negate()
            q_prev[pb.name] = turn.copy()

            tip_prev[pb.name] = tip_now[pb.name]
            tip_now[pb.name] = tip
            pb.rotation_quaternion = turn
            pb.keyframe_insert("rotation_quaternion", frame=frame)
            solved[pb.name] = m @ turn.to_matrix().to_4x4()
    return len(bones)
