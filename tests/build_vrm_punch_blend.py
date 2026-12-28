"""Build a live-playable Blender scene (.blend ONLY — NO video render!) animating the VRM character
with real CMU martial-arts punching mocap (143_23.bvh) retargeted via AMEA's world-space rest-offset solver.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import bpy
import bmesh
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.assets import load_anime_character, retarget_bvh_to_character
from engine.core import get_or_create_collection, reset_scene, rgb, setup_render
from engine.shaders.anime_npr import build_npr_cel_mat

OUT_BLEND = ROOT / "assets" / "samples" / "_out_sample" / "amea_vrm_punch_anim.blend"


def _curl_fists(arm: bpy.types.Object) -> None:
    """Fold all 5 fingers on both hands into martial-arts fists (roll-agnostic world-space rotation)."""
    for side, sgn in (("L", 1.0), ("R", -1.0)):
        for finger, c1, c2, c3 in (
            ("Index", 74, 86, 60),
            ("Middle", 78, 88, 62),
            ("Ring", 80, 90, 62),
            ("Little", 82, 92, 60),
        ):
            for seg, ang in ((1, c1), (2, c2), (3, c3)):
                bnm = f"J_Bip_{side}_{finger}{seg}"
                pb = arm.pose.bones.get(bnm)
                if pb is None:
                    continue
                bpy.context.view_layer.update()
                R_d = Matrix.Rotation(math.radians(sgn * ang), 3, Vector((0.0, 1.0, 0.0)))
                nw = (R_d @ pb.matrix.to_3x3()).to_4x4()
                nw.translation = pb.matrix.translation
                pb.matrix = nw
        for tnm, ax, ang in (
            (f"J_Bip_{side}_Thumb1", (0.0, 1.0, 0.0), sgn * 48.0),
            (f"J_Bip_{side}_Thumb1", (1.0, 0.0, 0.0), -28.0),
            (f"J_Bip_{side}_Thumb2", (0.0, 1.0, 0.0), sgn * 56.0),
        ):
            pb = arm.pose.bones.get(tnm)
            if pb is None:
                continue
            bpy.context.view_layer.update()
            R_d = Matrix.Rotation(math.radians(ang), 3, Vector(ax))
            nw = (R_d @ pb.matrix.to_3x3()).to_4x4()
            nw.translation = pb.matrix.translation
            pb.matrix = nw
    bpy.context.view_layer.update()


def main() -> None:
    OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
    vrm_path = ROOT / "assets" / "samples" / "vrm_sample.vrm"
    bvh_path = ROOT / "assets" / "mocap" / "143_23.bvh"

    reset_scene()
    sc = bpy.context.scene
    # Configure fast EEVEE viewport/preview settings for smooth Spacebar playback in Blender!
    setup_render(
        sc,
        engine="BLENDER_EEVEE",
        width=1280,
        height=720,
        fps=24,
        samples=16,
        motion_blur=False,
        view_transform="Standard",
        look="Medium High Contrast",
        exposure=0.0,
    )

    # Atmospheric dojo/twilight backdrop
    w = sc.world or bpy.data.worlds.new("AnimeDojoWorld")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.0
    cr.color_ramp.elements[0].color = rgb("#321b4d")
    cr.color_ramp.elements[1].position = 0.62
    cr.color_ramp.elements[1].color = rgb("#0d1226")
    nt.links.new(sep.outputs["Z"], cr.inputs["Factor"])
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = 1.0
    nt.links.new(cr.outputs["Color"], bg.inputs["Color"])
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    col = get_or_create_collection("Stage")
    me_f = bpy.data.meshes.new("DojoFloor")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=10, y_segments=10, size=6.0)
    bm.to_mesh(me_f)
    bm.free()
    fl = bpy.data.objects.new("DojoFloor", me_f)
    fl.data.materials.append(build_npr_cel_mat("FloorMat", "#282342", "#141126", rim_hex=None, rim_strength=0.0, ao_ink_dark=0.0))
    col.objects.link(fl)

    # Load sculpted VRM anime character + apply AMEA cel/ink shader
    char = load_anime_character(
        vrm_path,
        name="Fighter",
        location=(0.0, 0.0, 0.0),
        rotation_z_deg=0.0,
        stylize_npr=True,
        add_outline=True,
        outline_thickness=0.0020,
        outline_hex="#1c0e22",
        rim_hex="#7ce8ff",
        light_dir=(-0.78, -0.40, 0.48),
    )

    # Retarget REAL CMU martial-arts punching mocap (143_23.bvh) with sleeve tracking!
    ret = retarget_bvh_to_character(
        bvh_path,
        char,
        frame_start=1,
        step_twos=0,  # smooth 24 fps for live playback; change to 2 for classic 12 fps anime twos!
        scale=0.056,
        use_fps_scale=True,
        center_xy=True,
        ground_feet=True,
        extra_follow_bones={
            "J_Aim_L_TopsUpperArm": "upper_arm_L",
            "J_Aim_R_TopsUpperArm": "upper_arm_R",
        },
    )

    arm = char["armature"]
    face_obj = next((m for m in char["meshes"] if "face" in m.name.lower()), None)
    # Apply determined battle expression via VRM blend shapes!
    if face_obj and face_obj.data.shape_keys:
        kb = face_obj.data.shape_keys.key_blocks
        for nm, val in (
            ("Face_Blendshape.Fcl_BRW_Angry", 0.72),
            ("Face_Blendshape.Fcl_EYE_Angry", 0.35),
            ("Face_Blendshape.Fcl_MTH_Angry", 0.28),
        ):
            if nm in kb:
                kb[nm].value = val

    # Close hands into proper martial-arts fists (not flat open palms!)
    # Note: finger bones are NOT keyframed by mocap, so setting their rest pose holds fists throughout the clip!
    _curl_fists(arm)

    # Subtle dynamic anime orbit camera framing the full punching sequence (press Numpad 0 + Spacebar in Blender!)
    cd = bpy.data.cameras.new("ActionCam")
    cd.sensor_width = 36.0
    cd.lens = 42.0
    cam = bpy.data.objects.new("ActionCam", cd)
    col.objects.link(cam)
    sc.camera = cam
    f0, f1 = ret["frame_range"]
    for f in range(f0, f1 + 1, 6):
        t = (f - f0) / max(1, f1 - f0)
        ang = math.radians(-26.0 + 52.0 * t)
        dist = 3.15
        loc = Vector((math.sin(ang) * dist, -math.cos(ang) * dist, 1.18))
        tgt = Vector((0.0, 0.0, 0.90))
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

    # Numeric QA: verify limb lengths stay constant, floor contact stays clean, and punches actually travel fast!
    body_m = next((m for m in char["meshes"] if "body" in m.name.lower()), char["meshes"][0])
    dg = bpy.context.evaluated_depsgraph_get()
    hand_l_pos = []
    hand_r_pos = []
    hip_zs = []
    min_zs = []
    arm_lens_l = []
    for f in range(f0, f1 + 1):
        sc.frame_set(f)
        hl = arm.matrix_world @ arm.pose.bones["J_Bip_L_Hand"].head
        hr = arm.matrix_world @ arm.pose.bones["J_Bip_R_Hand"].head
        ua = arm.matrix_world @ arm.pose.bones["J_Bip_L_UpperArm"].head
        la = arm.matrix_world @ arm.pose.bones["J_Bip_L_LowerArm"].head
        hand_l_pos.append(hl.copy())
        hand_r_pos.append(hr.copy())
        hip_zs.append((arm.matrix_world @ arm.pose.bones["J_Bip_C_Hips"].head).z)
        arm_lens_l.append((la - ua).length)
        if f % 10 == 1:
            me_ev = body_m.evaluated_get(dg).to_mesh()
            if me_ev.vertices:
                min_zs.append(min((body_m.matrix_world @ v.co).z for v in me_ev.vertices))
            body_m.evaluated_get(dg).to_mesh_clear()

    max_l_spd = max((hand_l_pos[i + 1] - hand_l_pos[i]).length * 24.0 for i in range(len(hand_l_pos) - 1))
    max_r_spd = max((hand_r_pos[i + 1] - hand_r_pos[i]).length * 24.0 for i in range(len(hand_r_pos) - 1))
    len_drift_pct = (max(arm_lens_l) - min(arm_lens_l)) / max(1e-6, sum(arm_lens_l) / len(arm_lens_l)) * 100.0
    l_span = max((p - hand_l_pos[0]).length for p in hand_l_pos)
    r_span = max((p - hand_r_pos[0]).length for p in hand_r_pos)

    sc.frame_set(f0)
    # Set default viewport shading inside the .blend workspaces to MATERIAL preview so it looks crisp immediately!
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.shading.type = "MATERIAL"
                        sp.region_3d.view_perspective = "CAMERA"

    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    print("PUNCH_QA:", json.dumps({
        "blend_file": str(OUT_BLEND),
        "retarget": ret,
        "frames": f1 - f0 + 1,
        "duration_s": round((f1 - f0 + 1) / 24.0, 2),
        "arm_length_drift_pct": round(len_drift_pct, 4),
        "floor_min_z_range": [round(min(min_zs), 4), round(max(min_zs), 4)],
        "hip_z_range": [round(min(hip_zs), 3), round(max(hip_zs), 3)],
        "peak_hand_speed_mps": {"L": round(max_l_spd, 2), "R": round(max_r_spd, 2)},
        "max_fist_travel_m": {"L": round(l_span, 3), "R": round(r_span, 3)},
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()
