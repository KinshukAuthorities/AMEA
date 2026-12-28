"""Universal Anime Action & Scene Director for AMEA v3.

Drives ANY rigged humanoid (.vrm/.glb/.fbx with AMEA IK rig) across ALL anime scene scenarios:
- Locomotion: `idle_breath`, `walk_to`, `run_to`, `dash_step`
- Drama / Dialogue: `turn`, `point_at`, `crossed_arms` (real 2-bone IK!), `talk`, `auto_blink`
- Power-Up: `power_charge`
- Combat: `guard`, `jab`, `cross`, `punch`, `hook`, `uppercut`, `kick`, `roundhouse` with
  `block`, `duck`, `parry`, `hit` — world-locked feet, exact anatomical torque, clamped natural
  elbow/knee poles, straight non-broken wrists, closed anatomical fists, hitstop & viewport-safe VFX!
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple
import bpy
from mathutils import Matrix, Quaternion, Vector

from engine.animation.biomech_qa import audit_and_repair_actor
from engine.animation.lipsync import _fcurves
from engine.animation.sakuga_vfx import spawn_dust_puff, spawn_impact_star, spawn_shock_ring, spawn_speed_lines
from engine.char_forge.hand_pose import apply_hand_preset
from engine.char_forge.ik_rig import place, place_world, solve_safe_elbow_pole

EMOTIONS: Dict[str, Dict[str, float]] = {
    "neutral":    {"BRW_Angry": 0.0, "BRW_Fun": 0.0, "EYE_Angry": 0.0, "EYE_Close": 0.0, "MTH_A": 0.0, "MTH_Fun": 0.0, "MTH_Angry": 0.0},
    "angry":      {"BRW_Angry": 0.85, "EYE_Angry": 0.50, "MTH_Angry": 0.35, "MTH_A": 0.0},
    "determined": {"BRW_Angry": 0.60, "EYE_Angry": 0.32, "MTH_Fun": 0.12, "MTH_A": 0.0},
    "shout":      {"BRW_Angry": 0.90, "EYE_Angry": 0.45, "MTH_A": 0.95, "MTH_Angry": 0.0},
    "smirk":      {"BRW_Fun": 0.35, "BRW_Angry": 0.25, "MTH_Fun": 0.55, "MTH_Joy": 0.18},
    "shock":      {"BRW_Surprised": 0.85, "EYE_Surprised": 0.70, "MTH_O": 0.45},
    "pain":       {"BRW_Sorrow": 0.70, "EYE_Close": 1.0, "MTH_A": 0.62},
    "happy":      {"BRW_Fun": 0.60, "EYE_Fun": 0.40, "MTH_Joy": 0.65},
}

DEFAULT_GUARD: Dict[str, object] = dict(
    drop=0.085,
    lean=10.0,
    twist=-12.0,
    roll=0.0,
    head=5.0,
    lead=(0.24, 0.00, -0.06),
    rear=(0.15, -0.04, -0.04),
    lead_world=None,
    rear_world=None,
    lead_foot_world=None,
    rear_foot_world=None,
    lift=0.0,
    foot_pitch_L=0.0,
    foot_pitch_R=0.0,
    hand_preset_L="fist",
    hand_preset_R="fist",
)


class AnimeActor:
    """Universal controller for any AMEA-rigged humanoid across dialogue, locomotion & combat."""

    def __init__(self, res: dict, x: float = 0.0, y: float = 0.0, facing: int = 1, stance_width: float = 0.21):
        self.id: str = str(res.get("id", res["armature"].name))
        self.arm: bpy.types.Object = res["armature"]
        self.bm: Dict[str, str] = res["bone_map"]
        self.facing: int = 1 if facing >= 0 else -1
        self.x: float = float(x)
        self.y: float = float(y)
        self.stance_width: float = float(stance_width)
        self.q_prev: Dict[str, Quaternion] = {}
        self.ease: Dict[int, Tuple[str, str]] = {}
        self.face = next((o for o in res["meshes"] if "face" in o.name.lower()), None)

        self.arm.rotation_mode = "XYZ"
        self.arm.rotation_euler = (0.0, 0.0, self.facing * math.pi * 0.5)
        self.arm.location = (self.x, self.y, 0.0)
        bpy.context.view_layer.update()

        self.rest_foot_z: float = self.arm.data.bones[self.bm["foot_L"]].head_local.z
        self.foot_w: Dict[str, Vector] = {}
        self.reset_feet_to_stance(self.x)

        self._cur_hand_preset: Dict[str, str] = {"L": "", "R": ""}
        self.set_hands("relax", "relax")

    def rest(self, key: str) -> Vector:
        return self.arm.data.bones[self.bm[key]].head_local.copy()

    def world(self, key: str) -> Vector:
        bpy.context.view_layer.update()
        return self.arm.matrix_world @ self.arm.pose.bones[self.bm[key]].head

    def reset_feet_to_stance(self, center_x: Optional[float] = None) -> None:
        if center_x is not None:
            self.x = float(center_x)
        r_fl = self.arm.matrix_world @ self.rest("foot_L")
        r_fr = self.arm.matrix_world @ self.rest("foot_R")
        # Staggered athletic stance (neutral when standing calmly, bladed during combat)
        self.foot_w["L"] = Vector((self.x + self.facing * self.stance_width, self.y + (r_fl.y - self.y), self.rest_foot_z))
        self.foot_w["R"] = Vector((self.x - self.facing * self.stance_width, self.y + (r_fr.y - self.y), self.rest_foot_z))

    def set_facing(self, facing: int, frame: Optional[int] = None) -> None:
        self.facing = 1 if facing >= 0 else -1
        self.arm.rotation_euler = (0.0, 0.0, self.facing * math.pi * 0.5)
        if frame is not None:
            self.arm.keyframe_insert("rotation_euler", frame=frame)

    def set_hands(self, left_preset: str, right_preset: str, frame: Optional[int] = None) -> None:
        for side, preset in (("L", left_preset), ("R", right_preset)):
            if frame is not None or self._cur_hand_preset[side] != preset:
                apply_hand_preset(self.arm, side, preset, frame=frame)
                self._cur_hand_preset[side] = preset

    def set_emotion(self, frame: int, preset: str, weight: float = 1.0) -> None:
        if self.face is None or not self.face.data.shape_keys:
            return
        kb = self.face.data.shape_keys.key_blocks
        cfg = EMOTIONS.get(preset, EMOTIONS["neutral"])
        touched = set()
        for nm, val in cfg.items():
            k = kb.get("Face_Blendshape.Fcl_" + nm)
            if k:
                k.value = float(val) * float(weight)
                k.keyframe_insert("value", frame=frame)
                touched.add(nm)
        # Zero previously active emotional keys not in current preset
        for nm in ("BRW_Angry", "BRW_Fun", "BRW_Sorrow", "BRW_Surprised", "EYE_Angry", "EYE_Close", "EYE_Fun", "EYE_Surprised", "MTH_A", "MTH_O", "MTH_Fun", "MTH_Joy", "MTH_Angry"):
            if nm not in touched:
                k = kb.get("Face_Blendshape.Fcl_" + nm)
                if k:
                    k.value = 0.0
                    k.keyframe_insert("value", frame=frame)

    def auto_blink(self, start_f: int, end_f: int, period: int = 62) -> None:
        if self.face is None or not self.face.data.shape_keys:
            return
        k = self.face.data.shape_keys.key_blocks.get("Face_Blendshape.Fcl_EYE_Close")
        if k is None:
            return
        for f in range(start_f + 24, end_f - 6, period):
            for df, val in ((-1, 0.0), (0, 1.0), (2, 1.0), (4, 0.0)):
                k.value = val
                k.keyframe_insert("value", frame=f + df)

    def _turn_rel(self, key: str, pitch_deg: float, yaw_deg: float, roll_deg: float = 0.0) -> bpy.types.PoseBone:
        bn = self.bm[key]
        pb = self.arm.pose.bones[bn]
        rest3 = pb.bone.matrix_local.to_3x3().normalized()
        r_des = (
            Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
            @ Matrix.Rotation(math.radians(pitch_deg), 3, "X")
            @ Matrix.Rotation(math.radians(roll_deg), 3, "Y")
            @ rest3
        )
        m = r_des.to_4x4()
        m.translation = pb.matrix.translation.copy()
        saved_loc = pb.location.copy()
        pb.rotation_mode = "QUATERNION"
        pb.matrix = m
        pb.location = saved_loc
        if bn in self.q_prev and pb.rotation_quaternion.dot(self.q_prev[bn]) < 0.0:
            pb.rotation_quaternion.negate()
        self.q_prev[bn] = pb.rotation_quaternion.copy()
        bpy.context.view_layer.update()
        return pb

    def _natural_elbow_pole(self, side: str, hand_arm: Vector, chest_yaw_rad: float, pole_mode: str = "natural") -> Vector:
        """Delegate to singularity-proof anatomical pole solver (NEVER flips elbows above ears!)."""
        return solve_safe_elbow_pole(self.arm, side, hand_arm, chest_yaw_rad, pole_mode)

    def pose(
        self,
        state: dict,
        frame: Optional[int] = None,
        *,
        foot_world_override: Optional[Dict[str, Vector]] = None,
        knee_pole_override: Optional[Dict[str, Vector]] = None,
        elbow_mode: str = "natural",
        elbow_mode_per_side: Optional[Dict[str, str]] = None,
    ) -> None:
        s = {**DEFAULT_GUARD, **state}
        key = (lambda owner, path, f_at: owner.keyframe_insert(path, frame=f_at)) if frame is not None else (lambda *a: None)
        twist = float(s["twist"])
        lean = float(s["lean"])
        roll = float(s["roll"])
        drop = float(s["drop"])
        lift = float(s["lift"])

        self.arm.location = (self.x, self.y, 0.0)
        self.arm.rotation_euler = (0.0, 0.0, self.facing * math.pi * 0.5)
        bpy.context.view_layer.update()
        if frame is not None:
            key(self.arm, "location", frame)
            key(self.arm, "rotation_euler", frame)

        hips = self.arm.pose.bones[self.bm["hips"]]
        hips.location = hips.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, 0.0, lift - drop))
        bpy.context.view_layer.update()
        if frame is not None:
            key(hips, "location", frame)

        for bone_key, pch, yw, rl in (
            ("hips", lean * 0.22, twist * 0.42, roll * 0.45),
            ("spine", lean * 0.52, twist * 0.72, roll * 0.75),
            ("chest", lean * 1.00, twist * 1.00, roll * 1.00),
            ("neck", lean * 0.42, twist * 0.55, roll * 0.25),
            ("head", float(s["head"]), twist * 0.10, roll * -0.15),
        ):
            pb = self._turn_rel(bone_key, pch, yw, rl)
            if frame is not None:
                key(pb, "rotation_quaternion", frame)

        chest_yaw = math.radians(twist)
        spin_m = Matrix.Rotation(chest_yaw, 3, "Z")

        for name, side in (("L", "lead"), ("R", "rear")):
            sh_live = self.arm.pose.bones[self.bm["upper_arm_" + name]].head.copy()
            fwd, out, up = s[side]  # type: ignore[misc]
            sgn = 1.0 if name == "L" else -1.0
            hand_arm = sh_live + (spin_m @ Vector((sgn * out, -fwd, up)))
            if s[side + "_world"] is not None:
                hand_arm = self.arm.matrix_world.inverted() @ Vector(s[side + "_world"])  # type: ignore[arg-type]

            place(self.arm, "IK_hand_" + name, hand_arm)
            em = (elbow_mode_per_side or {}).get(name, elbow_mode)
            if em == "natural" and s.get("hand_preset_" + name) == "point":
                em = "point"
            place(self.arm, "POLE_hand_" + name, self._natural_elbow_pole(name, hand_arm, chest_yaw, em))

            # Feet strictly WORLD-LOCKED to anchors unless overridden!
            if foot_world_override and name in foot_world_override:
                f_world = Vector(foot_world_override[name])
            elif s[side + "_foot_world"] is not None:
                f_world = Vector(s[side + "_foot_world"])  # type: ignore[arg-type]
            else:
                bf = self.foot_w[name]
                f_world = Vector((bf.x, bf.y, bf.z + lift))

            fpitch = math.radians(float(s.get("foot_pitch_" + name, 0.0)))
            frot_w = Quaternion(Vector((0.0, 1.0, 0.0)), self.facing * fpitch) if abs(fpitch) > 1e-4 else Quaternion((1, 0, 0, 0))
            place_world(self.arm, "IK_foot_" + name, f_world, world_rot_delta=frot_w)

            if knee_pole_override and name in knee_pole_override:
                knee_arm = Vector(knee_pole_override[name])
            else:
                hip_l = self.arm.pose.bones[self.bm["upper_leg_" + name]].head.copy()
                foot_l = self.arm.matrix_world.inverted() @ f_world
                knee_arm = hip_l.lerp(foot_l, 0.45) + (spin_m @ Vector((sgn * 0.06, -0.58, 0.08)))
            place(self.arm, "POLE_foot_" + name, knee_arm)

            if frame is not None:
                for ctl in ("IK_hand_" + name, "POLE_hand_" + name, "IK_foot_" + name, "POLE_foot_" + name):
                    key(self.arm.pose.bones[ctl], "location", frame)
                    if ctl.startswith("IK_foot"):
                        key(self.arm.pose.bones[ctl], "rotation_quaternion", frame)

        self.set_hands(str(s["hand_preset_L"]), str(s["hand_preset_R"]), frame=frame)
        bpy.context.view_layer.update()

    def stretch(self, limb: str, frame: int, amount: float = 1.22) -> None:
        kind, s = limb[:4], limb[-1]
        pb = self.arm.pose.bones[self.bm[("lower_arm_" if kind == "hand" else "lower_leg_") + s]]
        inv = 1.0 / math.sqrt(max(1.0, amount))
        for f, sx, sy in ((frame - 1, 1.0, 1.0), (frame, inv, amount), (frame + 1, 1.0, 1.0)):
            pb.scale = (sx, sy, sx)
            pb.keyframe_insert("scale", frame=f)

    def watch(self, other: "AnimeActor") -> None:
        pb = self.arm.pose.bones[self.bm["head"]]
        axis = pb.bone.matrix_local.to_3x3().inverted() @ Vector((0.0, -1.0, 0.0))
        i = max(range(3), key=lambda n: abs(axis[n]))
        c = pb.constraints.new("DAMPED_TRACK")
        c.name, c.target, c.subtarget, c.head_tail = "gaze", other.arm, other.bm["chest"], 1.0
        c.track_axis = "TRACK_" + ("" if axis[i] > 0 else "NEGATIVE_") + "XYZ"[i]
        c.influence = 0.42

    def gaze(self, frame: int, amount: float) -> None:
        c = self.arm.pose.bones[self.bm["head"]].constraints.get("gaze")
        if c:
            c.influence = float(amount)
            c.keyframe_insert("influence", frame=frame)

    def apply_timing(self, *, step_twos: int = 2) -> None:
        act = self.arm.animation_data.action if self.arm.animation_data else None
        if act is None:
            return
        for fc in _fcurves(act):
            for k in fc.keyframe_points:
                if step_twos >= 2:
                    k.interpolation = "CONSTANT"
                else:
                    k.interpolation = "BEZIER"
                    k.handle_left_type = "AUTO_CLAMPED"
                    k.handle_right_type = "AUTO_CLAMPED"
            fc.update()


# ---------------------------------------------------------------------------
# UNIVERSAL ANIME SCENE ACTIONS (LOCOMOTION, DRAMA, ACTING, POWER-UP, COMBAT)
# ---------------------------------------------------------------------------

def action_walk_to(actor: AnimeActor, f0: int, f1: int, dest_x: float, stride_m: float = 0.36) -> None:
    """Grounded anime walk cycle with parabolic stepping arcs, hip bob & relaxed swinging arms."""
    x0 = actor.x
    dist = dest_x - x0
    n_steps = max(2, int(round(abs(dist) / stride_m)))
    step_f = max(4, (f1 - f0) // n_steps)
    prev_l = actor.foot_w["L"].copy()
    prev_r = actor.foot_w["R"].copy()
    for i in range(n_steps):
        fa = f0 + i * step_f
        fm = fa + step_f // 2
        fb = min(f1, fa + step_f)
        t_end = (i + 1) / n_steps
        cx = x0 + dist * t_end
        mover = "L" if i % 2 == 0 else "R"
        anchor = "R" if mover == "L" else "L"
        start_mv = prev_l if mover == "L" else prev_r
        stay_fw = prev_r if mover == "L" else prev_l
        end_mv = Vector((cx + actor.facing * (0.14 if mover == "L" else -0.02), start_mv.y, actor.rest_foot_z))
        mid_mv = start_mv.lerp(end_mv, 0.5) + Vector((0.0, 0.0, 0.085))
        actor.x = x0 + dist * ((i + 0.5) / n_steps)
        arm_swing = 0.14 if mover == "L" else -0.14
        actor.pose(dict(
            drop=0.04, lean=6.0, twist=8.0 if mover == "L" else -8.0, head=2.0,
            lead=(0.06 - arm_swing, 0.03, -0.22), rear=(0.06 + arm_swing, 0.03, -0.22),
            hand_preset_L="relax", hand_preset_R="relax",
        ), fm, foot_world_override={mover: mid_mv, anchor: stay_fw})
        actor.x = cx
        if mover == "L":
            prev_l = end_mv
        else:
            prev_r = end_mv
        actor.foot_w["L"], actor.foot_w["R"] = prev_l.copy(), prev_r.copy()
        actor.pose(dict(
            drop=0.075, lean=5.0, twist=6.0 if mover == "L" else -6.0, head=2.0,
            lead=(0.04 + arm_swing * 0.6, 0.02, -0.24), rear=(0.04 - arm_swing * 0.6, 0.02, -0.24),
            hand_preset_L="relax", hand_preset_R="relax",
        ), fb)
    actor.reset_feet_to_stance(dest_x)


def action_crossed_arms(actor: AnimeActor, f0: int, f1: int, emotion: str = "smirk") -> None:
    """TRUE 2-bone IK crossed-arms hero stance (upper-chest height, wrists tucked cleanly inside opposite biceps!)."""
    actor.set_emotion(f0, emotion)
    twist = -4.0
    actor.pose(dict(drop=0.04, lean=-2.0, twist=twist, head=2.0, hand_preset_L="relax", hand_preset_R="relax"), f0)
    sh_l = actor.world("upper_arm_L")
    sh_r = actor.world("upper_arm_R")
    sh_z = 0.5 * (sh_l.z + sh_r.z)
    chest_mid = (sh_l + sh_r) * 0.5
    f = actor.facing
    yaw_w = Matrix.Rotation(math.radians(twist), 3, "Z")
    fwd_w = yaw_w @ Vector((float(f), 0.0, 0.0))
    lat_l = (sh_l - chest_mid).normalized()
    lat_r = (sh_r - chest_mid).normalized()
    # Position wrists high across the sternum (7-10.5 cm below shoulders), tucked just inside opposite biceps!
    tgt_l = chest_mid + fwd_w * 0.145 + lat_r * 0.072 + Vector((0.0, 0.0, -0.108))
    tgt_r = chest_mid + fwd_w * 0.172 + lat_l * 0.068 + Vector((0.0, 0.0, -0.082))
    state = dict(
        drop=0.04, lean=-2.0, twist=twist, head=2.0,
        lead_world=tgt_l, rear_world=tgt_r,
        hand_preset_L="relax", hand_preset_R="relax",
    )
    actor.pose(state, f0 + 4, elbow_mode="crossed")
    actor.pose(state, f1, elbow_mode="crossed")


def apply_timing_mode(actor: AnimeActor, *, step_twos: int = 2) -> None:
    actor.apply_timing(step_twos=step_twos)


def action_run_to(actor: AnimeActor, f0: int, f1: int, dest_x: float, stride_m: float = 0.68) -> None:
    """True 4-phase anime sprint (Contact -> Absorb/Down -> Passing -> Airborne Drive) with 90° pumping elbows!"""
    x0 = actor.x
    dist = dest_x - x0
    dir_x = 1.0 if dist >= 0.0 else -1.0
    n_steps = max(2, int(round(abs(dist) / stride_m)))
    step_f = max(6, (f1 - f0) // n_steps)
    prev_l = actor.foot_w["L"].copy()
    prev_r = actor.foot_w["R"].copy()
    r_y_l = actor.arm.matrix_world @ actor.rest("foot_L")
    r_y_r = actor.arm.matrix_world @ actor.rest("foot_R")

    for i in range(n_steps):
        fa = f0 + i * step_f
        f_down = fa + max(1, step_f // 4)
        f_air = fa + max(2, (step_f * 2) // 3)
        fb = min(f1, fa + step_f)
        t0 = i / n_steps
        t1 = (i + 1) / n_steps
        mover = "L" if i % 2 == 0 else "R"
        anchor = "R" if mover == "L" else "L"
        sw = 1.0 if mover == "L" else -1.0  # +1: L forward, R back
        start_mv = prev_l if mover == "L" else prev_r
        stay_fw = prev_r if mover == "L" else prev_l
        end_mv = Vector((x0 + dist * t1 + dir_x * 0.16, r_y_l.y if mover == "L" else r_y_r.y, actor.rest_foot_z))

        # 1) Down / Absorb phase (planted foot holds rock-solid, hip compresses, 90° pumping elbows!)
        actor.x = x0 + dist * (t0 + (t1 - t0) * 0.30)
        pass_mv = start_mv.lerp(end_mv, 0.36) + Vector((0.0, 0.0, 0.24))
        actor.pose(dict(
            drop=0.145, lift=0.0, lean=26.0, twist=12.0 * sw, head=14.0,
            lead=(0.14 - 0.12 * sw, 0.10, -0.18 + 0.05 * sw),
            rear=(0.14 + 0.12 * sw, 0.10, -0.18 - 0.05 * sw),
            foot_pitch_L=0.0 if anchor == "L" else 28.0,
            foot_pitch_R=0.0 if anchor == "R" else 28.0,
            hand_preset_L="fist", hand_preset_R="fist",
        ), f_down, foot_world_override={anchor: stay_fw, mover: pass_mv}, elbow_mode="run")

        # 2) Airborne Flight / Drive phase (both feet clear ground, front knee drives high, compact rib-hugging elbows!)
        actor.x = x0 + dist * (t0 + (t1 - t0) * 0.72)
        drive_mv = Vector((x0 + dist * (t0 + (t1 - t0) * 0.88) + dir_x * 0.24, end_mv.y, actor.rest_foot_z + 0.15))
        trail_push = stay_fw + Vector((-dir_x * 0.10, 0.0, 0.16))
        actor.pose(dict(
            drop=0.04, lift=0.10, lean=29.0, twist=-14.0 * sw, head=16.0,
            lead=(0.20 + 0.14 * sw, 0.10, -0.14 + 0.06 * sw),
            rear=(0.20 - 0.14 * sw, 0.10, -0.14 - 0.06 * sw),
            foot_pitch_L=-20.0 if mover == "L" else 34.0,
            foot_pitch_R=-20.0 if mover == "R" else 34.0,
            hand_preset_L="fist", hand_preset_R="fist",
        ), f_air, foot_world_override={mover: drive_mv, anchor: trail_push}, elbow_mode="run")

        # 3) Contact heel/ball strike landing
        actor.x = x0 + dist * t1
        if mover == "L":
            prev_l = end_mv
        else:
            prev_r = end_mv
        actor.foot_w["L"], actor.foot_w["R"] = prev_l.copy(), prev_r.copy()
        trail_next = stay_fw + Vector((dir_x * 0.05, 0.0, 0.06))
        actor.pose(dict(
            drop=0.10, lift=0.0, lean=26.0, twist=-10.0 * sw, head=14.0,
            lead=(0.16 + 0.10 * sw, 0.10, -0.16 + 0.04 * sw),
            rear=(0.16 - 0.10 * sw, 0.10, -0.16 - 0.04 * sw),
            foot_pitch_L=-14.0 if mover == "L" else 22.0,
            foot_pitch_R=-14.0 if mover == "R" else 22.0,
            hand_preset_L="fist", hand_preset_R="fist",
        ), fb, foot_world_override={mover: end_mv, anchor: trail_next}, elbow_mode="run")

    actor.reset_feet_to_stance(dest_x)


def action_slide(
    actor: AnimeActor,
    f0: int,
    f1: int,
    dest_x: float,
    *,
    slide_leg: str = "L",
    spawn_vfx: bool = True,
) -> dict:
    """Dynamic anime baseball / parkour low slide: drop -> low heel-skimming slide -> brace -> pop-up ready."""
    x0 = actor.x
    f = actor.facing
    tuck_leg = "R" if slide_leg == "L" else "L"
    brace_hand = "R" if slide_leg == "L" else "L"
    bal_hand = "L" if slide_leg == "L" else "R"
    r_y_s = (actor.arm.matrix_world @ actor.rest("foot_" + slide_leg)).y
    r_y_t = (actor.arm.matrix_world @ actor.rest("foot_" + tuck_leg)).y
    fz = actor.rest_foot_z

    # Plant & coil into drop
    f_drop = f0 + 3
    f_mid = f0 + max(5, (f1 - f0) // 2)
    f_out = max(f_mid + 2, f1 - 3)
    actor.pose(dict(
        drop=0.28, lean=16.0, twist=8.0, head=10.0,
        lead=(0.16, 0.10, -0.10), rear=(0.08, 0.12, -0.18),
        hand_preset_L="open", hand_preset_R="open",
    ), f0)

    def _slide_at(px: float, fr: int, drop_m: float, lean_deg: float) -> None:
        actor.x = px
        # Front leg extended straight ahead skimming floor; rear leg tucked cleanly under thigh!
        fw_ext = Vector((px + f * 0.74, r_y_s, fz + 0.030))
        fw_tuck = Vector((px + f * 0.16, r_y_t - f * 0.08, fz + 0.045))
        # Trailing hand skims ground cleanly behind hip for balance; lead arm lifts diagonally forward!
        brace_w = Vector((px - f * 0.34, r_y_t * 1.15, 0.075))
        bal_w = Vector((px + f * 0.28, r_y_s * 1.15, 0.66))
        kw = {
            "drop": drop_m, "lift": 0.0, "lean": lean_deg, "twist": (-16.0 if slide_leg == "L" else 16.0),
            "roll": (-14.0 if slide_leg == "L" else 14.0), "head": 30.0,
            ("lead_world" if bal_hand == "L" else "rear_world"): bal_w,
            ("lead_world" if brace_hand == "L" else "rear_world"): brace_w,
            "foot_pitch_" + slide_leg: -36.0,
            "foot_pitch_" + tuck_leg: 20.0,
            "hand_preset_" + brace_hand: "open",
            "hand_preset_" + bal_hand: "relax",
        }
        kp_ext = actor.arm.matrix_world.inverted() @ Vector((px + f * 0.40, r_y_s, 0.56))
        kp_tuck = actor.arm.matrix_world.inverted() @ Vector((px + f * 0.40, r_y_t - 0.10, 0.34))
        actor.pose(
            kw, fr,
            foot_world_override={slide_leg: fw_ext, tuck_leg: fw_tuck},
            knee_pole_override={slide_leg: kp_ext, tuck_leg: kp_tuck},
            elbow_mode_per_side={brace_hand: "slide_brace", bal_hand: "natural"},
        )

    _slide_at(x0 + (dest_x - x0) * 0.16, f_drop, 0.62, -42.0)
    _slide_at(x0 + (dest_x - x0) * 0.58, f_mid, 0.66, -48.0)
    _slide_at(dest_x, f_out, 0.58, -36.0)
    actor.foot_w[slide_leg] = Vector((dest_x + f * 0.42, r_y_s, fz))
    actor.foot_w[tuck_leg] = Vector((dest_x + f * 0.04, r_y_t, fz))
    actor.set_emotion(f0, "determined")
    if spawn_vfx:
        for k, fr in enumerate((f_drop, f_drop + 4, f_mid, f_out - 1)):
            t = k / 3.0
            px = x0 + (dest_x - x0) * (0.14 + 0.72 * t)
            spawn_dust_puff(Vector((px, actor.y, 0.05)), fr, duration=8, count=3, direction_x=-f, radius=0.09, seed=fr)
        spawn_speed_lines(Vector((0.5 * (x0 + dest_x), actor.y, 0.55)), f, f_drop + 1, duration=max(3, f_out - f_drop), count=6, seed=f0)
    return {"slide_start_x": x0, "slide_end_x": dest_x, "min_head_z_approx": 0.96}


def action_jump_arc(
    actor: AnimeActor,
    f0: int,
    f1: int,
    dest_x: float,
    *,
    peak_height: float = 0.88,
    spawn_vfx: bool = True,
) -> dict:
    """High-arcing anime parkour jump: Pop-Up Launch -> Tuck -> Pike Apex Hang-Time -> Extend -> Compress Landing."""
    x0 = actor.x
    f = actor.facing
    fz = actor.rest_foot_z
    r_y_l = (actor.arm.matrix_world @ actor.rest("foot_L")).y
    r_y_r = (actor.arm.matrix_world @ actor.rest("foot_R")).y

    span = max(12, f1 - f0)
    f_take = f0 + 3
    f_rise = f0 + max(5, int(span * 0.30))
    f_apex = f0 + max(7, int(span * 0.52))
    f_fall = f0 + max(9, int(span * 0.76))
    f_land = f1 - 4
    f_rec = f1

    def _arc_z(t: float) -> float:
        return peak_height * 4.0 * t * (1.0 - t)

    # 1) Explosive push-off coil (feet grounded, knees bent deep!)
    actor.foot_w["L"] = Vector((x0 + f * 0.16, r_y_l, fz))
    actor.foot_w["R"] = Vector((x0 - f * 0.14, r_y_r, fz))
    actor.pose(dict(
        drop=0.34, lean=28.0, twist=0.0, head=14.0,
        lead=(0.06, 0.12, -0.18), rear=(-0.08, 0.14, -0.22),
        hand_preset_L="fist", hand_preset_R="fist",
    ), f0)
    actor.set_emotion(f0, "shout")

    # 2) Takeoff stretch (back toes pushing off, front knee exploding up!)
    t_t = 0.08
    px = x0 + (dest_x - x0) * t_t
    actor.x = px
    actor.pose(dict(
        drop=0.02, lift=0.14, lean=20.0, twist=-10.0, head=-4.0,
        lead=(0.24, 0.10, 0.06), rear=(0.14, 0.12, -0.06),
        foot_pitch_L=-24.0, foot_pitch_R=34.0,
        hand_preset_L="fist", hand_preset_R="fist",
    ), f_take, foot_world_override={
        "L": Vector((px + f * 0.28, r_y_l, fz + 0.44)),
        "R": Vector((x0 - f * 0.10, r_y_r, fz + 0.06)),
    }, elbow_mode="run")

    # 3) Rising athletic knee-tuck clearing obstacle! (Feet pulled UP near hip height!)
    t_r = 0.32
    px = x0 + (dest_x - x0) * t_r
    az = _arc_z(t_r)
    actor.x = px
    actor.pose(dict(
        drop=0.12, lift=az, lean=36.0, twist=-12.0, head=18.0,
        lead=(0.22, 0.14, -0.08), rear=(0.04, 0.18, -0.18),
        foot_pitch_L=-30.0, foot_pitch_R=30.0,
        hand_preset_L="fist", hand_preset_R="open",
    ), f_rise, foot_world_override={
        "L": Vector((px + f * 0.34, r_y_l, fz + az + 0.42)),
        "R": Vector((px - f * 0.16, r_y_r, fz + az + 0.34)),
    }, elbow_mode="run")

    # 4) Apex stylish anime vault/tuck silhouette (hang-time peak — dynamic leaning coil!)
    t_a = 0.52
    px = x0 + (dest_x - x0) * t_a
    az = _arc_z(t_a)
    actor.x = px
    actor.pose(dict(
        drop=0.14, lift=az, lean=42.0, twist=18.0, roll=12.0, head=22.0,
        lead=(0.26, 0.18, -0.06), rear=(-0.06, 0.24, -0.14),
        foot_pitch_L=-34.0, foot_pitch_R=32.0,
        hand_preset_L="open", hand_preset_R="fist",
    ), f_apex, foot_world_override={
        "L": Vector((px + f * 0.42, r_y_l, fz + az + 0.44)),
        "R": Vector((px - f * 0.24, r_y_r, fz + az + 0.36)),
    }, elbow_mode="run")

    # 5) Descent reach toward ground
    t_f = 0.78
    px = x0 + (dest_x - x0) * t_f
    az = _arc_z(t_f)
    actor.x = px
    actor.pose(dict(
        drop=0.06, lift=az, lean=22.0, twist=6.0, head=18.0,
        lead=(0.22, 0.16, -0.12), rear=(-0.02, 0.20, -0.18),
        foot_pitch_L=-18.0, foot_pitch_R=14.0,
        hand_preset_L="open", hand_preset_R="open",
    ), f_fall, foot_world_override={
        "L": Vector((px + f * 0.28, r_y_l, max(fz + 0.10, fz + az + 0.08))),
        "R": Vector((px - f * 0.16, r_y_r, max(fz + 0.12, fz + az + 0.18))),
    }, elbow_mode="run")

    # 6) Impact superhero/parkour compress landing (rear arm stays BELOW shoulder height!)
    actor.x = dest_x
    actor.foot_w["L"] = Vector((dest_x + f * 0.22, r_y_l, fz))
    actor.foot_w["R"] = Vector((dest_x - f * 0.16, r_y_r, fz))
    actor.pose(dict(
        drop=0.40, lift=0.0, lean=32.0, twist=-14.0, head=16.0,
        lead_world=Vector((dest_x + f * 0.28, r_y_l, 0.10)),
        rear=(0.02, 0.22, -0.24),
        hand_preset_L="fist", hand_preset_R="open",
    ), f_land, elbow_mode_per_side={"L": "slide_brace", "R": "rear_recoil"})
    actor.set_emotion(f_land, "determined")

    # 7) Spring back to athletic stance
    actor.pose(dict(
        drop=0.12, lean=12.0, twist=-8.0, head=4.0,
        lead=(0.20, 0.06, -0.14), rear=(0.12, 0.06, -0.16),
        hand_preset_L="fist", hand_preset_R="fist",
    ), f_rec, elbow_mode="run")

    if spawn_vfx:
        spawn_dust_puff(Vector((x0, actor.y, 0.04)), f0 + 1, duration=8, count=4, direction_x=-f, radius=0.09, seed=f0)
        spawn_speed_lines(Vector((x0 + (dest_x - x0) * 0.45, actor.y, 1.15)), f, f_rise, duration=4, count=5, seed=f_rise)
        spawn_shock_ring(Vector((dest_x, actor.y, 0.10)), f_land, duration=6, start_r=0.08, end_r=0.58)
        spawn_dust_puff(Vector((dest_x, actor.y, 0.05)), f_land, duration=10, count=6, direction_x=f, radius=0.12, seed=f_land)
    return {"overhead_frames": set(range(f_take, f_take + 2)), "peak_height_m": peak_height}


def action_slide_jump_combo(
    actor: AnimeActor,
    f0: int,
    *,
    run_dist: float = 2.6,
    slide_dist: float = 1.9,
    jump_dist: float = 2.5,
    peak_height: float = 0.92,
    spawn_vfx: bool = True,
) -> dict:
    """Signature parkour combo: Full Sprint -> Low Baseball Slide -> Pop-Up Jump Arc -> Superhero Landing!"""
    f = actor.facing
    x0 = actor.x
    f_run_end = f0 + 28
    f_slide_start = f_run_end + 1
    f_slide_end = f_slide_start + 18
    f_jump_start = f_slide_end + 2
    f_jump_end = f_jump_start + 26
    f_sprint_out = f_jump_end + 24

    action_run_to(actor, f0, f_run_end, x0 + f * run_dist, stride_m=0.68)
    s_info = action_slide(actor, f_slide_start, f_slide_end, x0 + f * (run_dist + slide_dist), spawn_vfx=spawn_vfx)
    j_info = action_jump_arc(actor, f_jump_start, f_jump_end, x0 + f * (run_dist + slide_dist + jump_dist), peak_height=peak_height, spawn_vfx=spawn_vfx)
    action_run_to(actor, f_jump_end + 2, f_sprint_out, x0 + f * (run_dist + slide_dist + jump_dist + 2.0), stride_m=0.70)
    return {
        "frame_end": f_sprint_out,
        "slide_range_x": (x0 + f * run_dist, x0 + f * (run_dist + slide_dist)),
        "jump_range_x": (x0 + f * (run_dist + slide_dist), x0 + f * (run_dist + slide_dist + jump_dist)),
        "overhead_frames": j_info["overhead_frames"],
        "slide_info": s_info,
        "key_frames": {
            "sprint": f0 + 12,
            "slide_enter": f_slide_start + 3,
            "slide_mid": (f_slide_start + f_slide_end) // 2,
            "launch": f_jump_start + 3,
            "apex": (f_jump_start + f_jump_end) // 2,
            "landing": f_jump_end - 4,
            "sprint_out": f_sprint_out - 8,
        },
    }


def action_dash_step(actor: AnimeActor, f0: int, f1: int, dest_x: float, *, spawn_vfx: bool = True) -> None:
    """Shonen burst-dash: low coil -> instantaneous streak -> skid stop with speed lines."""
    x0 = actor.x
    f = 1 if dest_x >= x0 else -1
    actor.pose(dict(drop=0.22, lean=28.0, twist=-14.0, head=16.0, lead=(0.14, 0.06, -0.10), rear=(-0.08, 0.10, -0.14)), f0)
    actor.x = dest_x
    actor.reset_feet_to_stance(dest_x)
    actor.pose(dict(drop=0.18, lean=32.0, twist=12.0, head=16.0, lead=(-0.04, 0.12, -0.14), rear=(-0.10, 0.14, -0.14)), max(f0 + 2, f1 - 2))
    actor.pose(dict(drop=0.10, lean=10.0, twist=-10.0, head=4.0), f1)
    if spawn_vfx:
        spawn_speed_lines(Vector((0.5 * (x0 + dest_x), actor.y, actor.world("chest").z)), f, f0 + 1, duration=max(2, (f1 - f0) // 2), count=6, seed=f0)


def action_talk(actor: AnimeActor, f0: int, f1: int, *, emotion: str = "determined", hand: str = "L") -> None:
    """Dialogue acting beat: animated mouth vowels, expressive open-hand gestures & subtle head nods."""
    actor.set_emotion(f0, emotion)
    kb = actor.face.data.shape_keys.key_blocks if (actor.face and actor.face.data.shape_keys) else None
    vowels = ("MTH_A", "MTH_O", "MTH_E", "MTH_I", "MTH_U")
    side = "lead" if hand == "L" else "rear"
    opp = "rear" if hand == "L" else "lead"
    for idx, fr in enumerate(range(f0, f1 + 1, 4)):
        ph = idx % 3
        lift_z = -0.02 if ph == 0 else (0.04 if ph == 1 else -0.06)
        head_p = 2.0 if ph == 1 else -2.0
        actor.pose(dict(
            drop=0.05, lean=2.0 + ph * 1.5, twist=-6.0 + ph * 3.0, head=head_p,
            **{side: (0.20, 0.08 + ph * 0.02, lift_z), opp: (0.06, 0.06, -0.20),
               "hand_preset_" + hand: "open" if ph != 2 else "relax",
               "hand_preset_" + ("R" if hand == "L" else "L"): "relax"},
        ), fr)
        if kb:
            for v in vowels:
                k = kb.get("Face_Blendshape.Fcl_" + v)
                if k:
                    k.value = 0.0
                    k.keyframe_insert("value", frame=fr)
            active_v = vowels[idx % len(vowels)]
            k = kb.get("Face_Blendshape.Fcl_" + active_v)
            if k:
                k.value = 0.68 if idx % 2 == 0 else 0.35
                k.keyframe_insert("value", frame=fr)
    if kb:
        for v in vowels:
            k = kb.get("Face_Blendshape.Fcl_" + v)
            if k:
                k.value = 0.0
                k.keyframe_insert("value", frame=f1 + 2)


def action_parry(actor: AnimeActor, contact: int, hand: str = "L", *, spawn_vfx: bool = True) -> None:
    """Crisp outward deflection parry with `chop` hand preset, hip drop & bright clash ring."""
    side = "lead" if hand == "L" else "rear"
    opp = "rear" if hand == "L" else "lead"
    actor.pose(dict(drop=0.10, lean=4.0, twist=(-18.0 if hand == "L" else 18.0), **{side: (0.14, -0.06, 0.04), opp: (0.14, 0.02, -0.08), "hand_preset_" + hand: "chop"}), contact - 4)
    actor.pose(dict(drop=0.14, lean=10.0, twist=(14.0 if hand == "L" else -14.0), **{side: (0.28, 0.14, 0.06), opp: (0.10, 0.06, -0.10), "hand_preset_" + hand: "chop"}), contact)
    actor.pose({}, contact + 8)
    if spawn_vfx:
        pt = actor.world("hand_" + hand)
        spawn_impact_star(pt, contact, duration=2, radius=0.14, color=(0.85, 0.96, 1.0))
        spawn_shock_ring(pt, contact, duration=3, start_r=0.05, end_r=0.28)


def action_point_at(actor: AnimeActor, f0: int, f1: int, target_world: Vector, hand: str = "R") -> None:
    """Dramatic anime pointing pose with index extended (`point` hand preset) & locked gaze."""
    actor.set_emotion(f0, "determined")
    side = "lead" if hand == "L" else "rear"
    opp = "rear" if hand == "L" else "lead"
    actor.pose(dict(
        drop=0.06, lean=8.0, twist=(14.0 if hand == "R" else -14.0), head=0.0,
        **{side + "_world": actor.world("upper_arm_" + hand).lerp(target_world, 0.72),
           opp: (-0.04, 0.08, -0.22),
           "hand_preset_" + hand: "point",
           "hand_preset_" + ("R" if hand == "L" else "L"): "fist"},
    ), f0 + 4, elbow_mode="point")
    actor.pose(dict(
        drop=0.06, lean=8.0, twist=(14.0 if hand == "R" else -14.0), head=0.0,
        **{side + "_world": actor.world("upper_arm_" + hand).lerp(target_world, 0.72),
           opp: (-0.04, 0.08, -0.22),
           "hand_preset_" + hand: "point",
           "hand_preset_" + ("R" if hand == "L" else "L"): "fist"},
    ), f1, elbow_mode="point")


def action_power_charge(actor: AnimeActor, f0: int, f1: int) -> None:
    """Shonen anime power-up stance: low crouch, clenched fists pulled to ribs, head thrown back shouting!"""
    actor.set_emotion(f0, "angry")
    actor.pose(dict(
        drop=0.22, lean=-6.0, twist=0.0, head=-16.0,
        lead=(-0.02, 0.14, -0.14), rear=(-0.02, 0.14, -0.14),
        hand_preset_L="fist", hand_preset_R="fist",
    ), f0 + 4)
    actor.set_emotion(f0 + 6, "shout")
    actor.pose(dict(
        drop=0.26, lean=-10.0, twist=0.0, head=-24.0,
        lead=(-0.06, 0.18, -0.12), rear=(-0.06, 0.18, -0.12),
        hand_preset_L="fist", hand_preset_R="fist",
    ), f1)
    actor.set_emotion(f1, "determined")


def action_strike(
    attacker: AnimeActor,
    defender: AnimeActor,
    contact: int,
    kind: str,
    hand: str,
    outcome: str,
    *,
    spawn_vfx: bool = True,
) -> dict:
    """Crisp sakuga exchange with world-locked feet, exact torque, clamped elbows, hitstop & viewport-safe VFX."""
    f = attacker.facing
    sgn = 1.0 if hand == "L" else -1.0
    is_punch = kind in ("punch", "jab", "cross", "hook", "uppercut")
    side = "lead" if hand == "L" else "rear"
    opp = "rear" if hand == "L" else "lead"
    limb = ("hand" if is_punch else "foot") + hand

    start_x = attacker.x
    base_def_x = defender.x
    start_l = attacker.foot_w["L"].copy()
    start_r = attacker.foot_w["R"].copy()

    block_state = dict(
        drop=0.14, lean=6.0, twist=-14.0, head=8.0,
        lead=(0.25, -0.06, 0.03), rear=(0.21, -0.09, -0.02),
        hand_preset_L="fist", hand_preset_R="fist",
    )
    duck_state = dict(
        drop=0.38, lean=36.0, twist=-18.0, head=14.0,
        lead=(0.16, 0.04, -0.08), rear=(0.12, 0.04, -0.08),
        hand_preset_L="fist", hand_preset_R="fist",
    )
    flung_state = dict(
        drop=0.10, lean=-22.0, twist=16.0, head=-28.0,
        lead=(0.14, 0.16, -0.14), rear=(0.06, 0.18, -0.14),
        hand_preset_L="relax", hand_preset_R="relax",
    )

    defender.pose(block_state if outcome == "block" else {})
    if outcome == "block":
        point = (defender.world("lower_arm_L") + defender.world("hand_L")) * 0.5 if is_punch else defender.world("chest") + Vector((-f * 0.12, 0.0, -0.04))
    elif not is_punch:
        point = defender.world("chest") + Vector((-f * 0.12, 0.0, -0.02))
    else:
        point = defender.world("head") + Vector((-f * 0.09, 0.0, -0.03))
    end = point - Vector((f * (0.040 if is_punch else 0.055), 0.0, 0.0))
    world_key = side + ("_world" if is_punch else "_foot_world")

    wind_yaw = -26.0 if hand == "R" else 26.0
    hit_yaw = 34.0 if hand == "R" else -34.0
    if is_punch:
        if kind == "hook":
            wind = dict(twist=wind_yaw * 1.2, lean=4.0, drop=0.14, **{side: (-0.04, 0.30, -0.02), opp: (0.20, -0.04, -0.02)})
            hit = dict(twist=hit_yaw * 1.1, lean=16.0, drop=0.12, **{opp: (-0.04, 0.08, -0.12)})
            em = "hook"
        elif kind == "uppercut":
            wind = dict(twist=wind_yaw, lean=20.0, drop=0.25, **{side: (0.06, 0.14, -0.24), opp: (0.20, -0.04, 0.00)})
            hit = dict(twist=hit_yaw * 0.9, lean=-6.0, drop=0.02, **{opp: (-0.04, 0.08, -0.12)})
            em = "natural"
        else:
            wind = dict(twist=wind_yaw, lean=-2.0, drop=0.13, **{side: (-0.06, 0.08, -0.06), opp: (0.24, -0.02, -0.04)})
            hit = dict(twist=hit_yaw, lean=18.0, drop=0.11, **{opp: (-0.10, 0.06, -0.10)})
            em = "natural"
    else:
        wind = dict(twist=wind_yaw * 0.85, lean=-8.0, drop=0.06, lead=(0.18, 0.04, -0.04), rear=(0.14, -0.02, -0.06), **{"foot_pitch_" + hand: 24.0})
        hit = dict(twist=hit_yaw * 0.82, lean=-22.0, drop=0.03, lead=(0.12, 0.14, -0.08), rear=(-0.06, 0.18, -0.14), **{"foot_pitch_" + hand: -26.0})
        em = "natural"

    # Compute exact world X for ~94% extension contact
    upper, lower, tip = ("upper_arm_", "lower_arm_", "hand_") if is_punch else ("upper_leg_", "lower_leg_", "foot_")
    attacker.pose({**hit, world_key: end}, elbow_mode=em)
    root = attacker.world(upper + hand)
    mid = attacker.world(lower + hand)
    reach = 0.96 * ((mid - root).length + (attacker.world(tip + hand) - mid).length)
    gap = math.sqrt(max(reach * reach - (end.y - root.y) ** 2 - (end.z - root.z) ** 2, 0.02))
    final_x = end.x - f * gap
    final_l = Vector((final_x + f * (attacker.stance_width + 0.04), start_l.y, attacker.rest_foot_z))
    final_r = Vector((final_x - f * (attacker.stance_width + 0.02), start_r.y, attacker.rest_foot_z))

    attacker.x = start_x
    attacker.foot_w["L"], attacker.foot_w["R"] = start_l.copy(), start_r.copy()
    attacker.pose({}, contact - 16)

    if is_punch:
        step_mid_l = start_l.lerp(final_l, 0.5) + Vector((0.0, 0.0, 0.11))
        attacker.x = start_x + (final_x - start_x) * 0.18
        attacker.pose(wind, contact - 10, foot_world_override={"L": step_mid_l, "R": start_r}, elbow_mode=em)
        attacker.x = start_x + (final_x - start_x) * 0.30
        attacker.pose(wind, contact - 5, foot_world_override={"L": final_l, "R": start_r}, elbow_mode=em)
        attacker.x = final_x
        attacker.foot_w["L"], attacker.foot_w["R"] = final_l.copy(), final_r.copy()
        attacker.pose({**hit, world_key: end}, elbow_mode=em)
        sh_hit = attacker.world("upper_arm_" + hand)
        mid_pt = sh_hit.lerp(end, 0.72)
        mid_pt.z = min(mid_pt.z, max(sh_hit.z, end.z) + 0.02)
        if kind == "hook":
            mid_pt.y -= 0.22 * sgn
        attacker.pose({**hit, world_key: mid_pt}, contact - 2, elbow_mode=em)
        attacker.stretch(limb, contact - 2, amount=1.22)
        for fr in (contact, contact + 2, contact + 4):
            attacker.pose({**hit, world_key: end}, fr, elbow_mode=em)
    else:
        sup = "R" if hand == "L" else "L"
        sup_s = start_r if sup == "R" else start_l
        sup_f = final_r if sup == "R" else final_l
        hip_k = attacker.world("upper_leg_" + hand)
        cham = Vector((attacker.x + f * 0.22, hip_k.y, hip_k.z - 0.18))
        ckp = attacker.rest("upper_leg_" + hand) + Vector((sgn * 0.08, -0.62, 0.38))
        attacker.pose(wind, contact - 9, foot_world_override={hand: cham, sup: sup_s}, knee_pole_override={hand: ckp})
        attacker.pose(wind, contact - 5, foot_world_override={hand: cham, sup: sup_s}, knee_pole_override={hand: ckp})
        attacker.x = final_x
        attacker.foot_w[sup] = sup_f.copy()
        attacker.pose({**hit, world_key: cham.lerp(end, 0.65)}, contact - 2, foot_world_override={sup: sup_f}, knee_pole_override={hand: ckp})
        attacker.stretch(limb, contact - 2, amount=1.20)
        for fr in (contact, contact + 2, contact + 4):
            attacker.pose({**hit, world_key: end}, fr, foot_world_override={sup: sup_f}, knee_pole_override={hand: ckp})
        attacker.foot_w["L"], attacker.foot_w["R"] = final_l.copy(), final_r.copy()

    attacker.pose({}, contact + 10)
    attacker.set_emotion(contact - 10, "angry")
    attacker.set_emotion(contact - 2, "shout")
    attacker.set_emotion(contact + 10, "determined")

    # Synchronized defender response (using `rear_recoil` elbow mode so arms NEVER twist behind spine!)
    dl, dr = defender.foot_w["L"].copy(), defender.foot_w["R"].copy()
    defender.pose({}, contact - 8)
    if outcome == "duck":
        defender.pose(duck_state, contact - 2)
        defender.pose(duck_state, contact + 4)
        defender.pose({}, contact + 10)
    elif outcome == "block":
        defender.pose(block_state, contact - 3)
        defender.pose(block_state, contact + 1)
        defender.x = base_def_x + f * 0.18
        defender.foot_w["L"] = dl + Vector((f * 0.18, 0.0, 0.0))
        defender.foot_w["R"] = dr + Vector((f * 0.18, 0.0, 0.0))
        defender.pose({**block_state, "drop": 0.16, "lean": -6.0}, contact + 5)
        defender.pose({}, contact + 11)
    else:
        defender.pose({}, contact)
        defender.pose(dict(head=-24.0, twist=18.0, lean=-12.0, drop=0.14, hand_preset_L="relax", hand_preset_R="relax"), contact + 2, elbow_mode="rear_recoil")
        defender.pose(dict(head=-30.0, twist=20.0, lean=-18.0, drop=0.12, hand_preset_L="relax", hand_preset_R="relax"), contact + 4, elbow_mode="rear_recoil")
        defender.set_emotion(contact + 1, "pain")
        defender.set_emotion(contact + 16, "angry")
        for fr, gval in ((contact, 0.42), (contact + 2, 0.0), (contact + 12, 0.0), (contact + 18, 0.42)):
            defender.gaze(fr, gval)
        defender.x = base_def_x + f * 0.28
        defender.foot_w["L"] = dl + Vector((f * 0.28, 0.0, 0.0))
        defender.foot_w["R"] = dr + Vector((f * 0.28, 0.0, 0.0))
        defender.pose({**flung_state, "lift": 0.15}, contact + 7, elbow_mode="rear_recoil")
        defender.x = base_def_x + f * 0.46
        defender.foot_w["L"] = dl + Vector((f * 0.46, 0.0, 0.0))
        defender.foot_w["R"] = dr + Vector((f * 0.46, 0.0, 0.0))
        defender.pose({**flung_state, "lift": 0.0, "drop": 0.24, "lean": 10.0}, contact + 12, elbow_mode="rear_recoil")
        defender.pose({}, contact + 18)

    if spawn_vfx:
        spawn_speed_lines(point, f, contact - 2, duration=2, count=5, seed=contact)
        if outcome != "duck":
            col_fx = (1.0, 0.84, 0.22) if outcome == "hit" else (0.94, 0.97, 1.0)
            spawn_impact_star(point, contact, duration=3, radius=0.23 if outcome == "hit" else 0.13, color=col_fx)
            spawn_shock_ring(point, contact, duration=4, start_r=0.06, end_r=0.38 if outcome == "hit" else 0.22)

    return {"point": point, "end": end, "bone": ("hand_" if is_punch else "foot_") + hand}


def compile_scene_beats(actors: Dict[str, AnimeActor], beats: Sequence[dict]) -> List[dict]:
    """Compile declarative anime scene JSON beats across locomotion, acting, dialogue, power-ups & combat."""
    logs: List[dict] = []
    for beat in beats:
        act_type = str(beat["action"])
        who = actors[str(beat["actor"])]
        if act_type == "walk_to":
            action_walk_to(who, int(beat["f0"]), int(beat["f1"]), float(beat["dest_x"]), float(beat.get("stride_m", 0.36)))
        elif act_type == "run_to":
            action_run_to(who, int(beat["f0"]), int(beat["f1"]), float(beat["dest_x"]), float(beat.get("stride_m", 0.68)))
        elif act_type == "slide":
            logs.append(action_slide(who, int(beat["f0"]), int(beat["f1"]), float(beat["dest_x"]), slide_leg=str(beat.get("slide_leg", "L")), spawn_vfx=bool(beat.get("vfx", True))))
        elif act_type == "jump_arc":
            logs.append(action_jump_arc(who, int(beat["f0"]), int(beat["f1"]), float(beat["dest_x"]), peak_height=float(beat.get("peak_height", 0.88)), spawn_vfx=bool(beat.get("vfx", True))))
        elif act_type == "slide_jump_combo":
            logs.append(action_slide_jump_combo(who, int(beat["f0"]), run_dist=float(beat.get("run_dist", 2.6)), slide_dist=float(beat.get("slide_dist", 1.9)), jump_dist=float(beat.get("jump_dist", 2.5)), peak_height=float(beat.get("peak_height", 0.92)), spawn_vfx=bool(beat.get("vfx", True))))
        elif act_type == "dash_step":
            action_dash_step(who, int(beat["f0"]), int(beat["f1"]), float(beat["dest_x"]), spawn_vfx=bool(beat.get("vfx", True)))
        elif act_type == "crossed_arms":
            action_crossed_arms(who, int(beat["f0"]), int(beat["f1"]), str(beat.get("emotion", "smirk")))
        elif act_type == "point_at":
            tgt = actors[str(beat["target"])].world("head") if isinstance(beat["target"], str) else Vector(beat["target"])
            action_point_at(who, int(beat["f0"]), int(beat["f1"]), tgt, str(beat.get("hand", "R")))
        elif act_type == "talk":
            action_talk(who, int(beat["f0"]), int(beat["f1"]), emotion=str(beat.get("emotion", "determined")), hand=str(beat.get("hand", "L")))
        elif act_type == "power_charge":
            action_power_charge(who, int(beat["f0"]), int(beat["f1"]))
        elif act_type == "parry":
            action_parry(who, int(beat["contact"]), str(beat.get("hand", "L")), spawn_vfx=bool(beat.get("vfx", True)))
        elif act_type == "strike":
            tgt_actor = actors[str(beat["target"])]
            info = action_strike(
                who, tgt_actor, int(beat["contact"]), str(beat.get("kind", "punch")),
                str(beat.get("hand", "R")), str(beat.get("outcome", "hit")),
                spawn_vfx=bool(beat.get("vfx", True)),
            )
            logs.append({"contact": int(beat["contact"]), "actor": who.id, **info})
        else:
            raise ValueError(f"Unknown scene beat action: {act_type}")
    return logs


def verify_and_fix_scene(
    actors: Sequence[AnimeActor],
    f_start: int,
    f_end: int,
    *,
    overhead_frames_by_actor: Optional[Dict[str, set]] = None,
    fist_frames_by_actor: Optional[Dict[str, set]] = None,
    auto_repair: bool = True,
) -> Dict[str, dict]:
    """Run the universal biomechanical audit + auto-repair across all actors in ANY scene."""
    out = {}
    for act in actors:
        oh = (overhead_frames_by_actor or {}).get(act.id, set())
        ff = (fist_frames_by_actor or {}).get(act.id, set())
        out[act.id] = audit_and_repair_actor(
            act, f_start, f_end,
            allow_overhead_frames=oh,
            fist_check_frames=ff,
            auto_repair=auto_repair,
        )
    return out
