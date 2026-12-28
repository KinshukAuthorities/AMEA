"""Render 1 high-craft turnaround + face & 5-finger hand close-up sample of an imported .vrm anime character styled by AMEA."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.assets import load_anime_character
from engine.core import get_or_create_collection, reset_scene, rgb, setup_render
from engine.shaders.anime_npr import build_npr_cel_mat

OUT_DIR = ROOT / "assets" / "samples" / "_out_sample"


def _rotate_bone_world(arm: bpy.types.Object, bone_name: str, axis_world: tuple[float, float, float], deg: float) -> None:
    """Apply an exact world-space delta rotation around axis_world on top of the current pose (roll-agnostic for glTF bones!)."""
    pb = arm.pose.bones.get(bone_name)
    if pb is None:
        return
    bpy.context.view_layer.update()
    R_delta = Matrix.Rotation(math.radians(deg), 3, Vector(axis_world).normalized())
    cur_m = pb.matrix.to_3x3()
    target_m = R_delta @ cur_m
    new_world = target_m.to_4x4()
    new_world.translation = pb.matrix.translation
    pb.matrix = new_world
    bpy.context.view_layer.update()


def _apply_relaxed_hero_pose(arm: bpy.types.Object, face_obj: bpy.types.Object | None) -> None:
    """Turn stiff T-pose into a natural relaxed anime stance with curled 5-finger hands & soft smile."""
    # Subtle natural weight shift & confident torso line
    _rotate_bone_world(arm, "J_Bip_C_Hips", (0.0, 1.0, 0.0), -2.5)
    _rotate_bone_world(arm, "J_Bip_C_Spine", (0.0, 1.0, 0.0), 1.8)
    _rotate_bone_world(arm, "J_Bip_C_Chest", (0.0, 0.0, 1.0), -4.0)
    _rotate_bone_world(arm, "J_Bip_C_Neck", (0.0, 1.0, 0.0), 1.5)
    _rotate_bone_world(arm, "J_Bip_C_Head", (0.0, 0.0, 1.0), 4.5)
    _rotate_bone_world(arm, "J_Bip_C_Head", (1.0, 0.0, 0.0), 2.5)

    # Relax shoulders & drop arms gracefully from horizontal T-pose (+X left, -X right)
    # Right-hand rule: +Y x +X = -Z, so +deg around +Y drops LEFT arm; -deg around +Y drops RIGHT arm.
    _rotate_bone_world(arm, "J_Bip_L_Shoulder", (0.0, 1.0, 0.0), 6.0)
    _rotate_bone_world(arm, "J_Aim_L_TopsUpperArm", (0.0, 1.0, 0.0), 56.0)
    _rotate_bone_world(arm, "J_Aim_L_TopsUpperArm", (0.0, 0.0, 1.0), -6.0)
    _rotate_bone_world(arm, "J_Bip_L_UpperArm", (0.0, 1.0, 0.0), 64.0)
    _rotate_bone_world(arm, "J_Bip_L_UpperArm", (0.0, 0.0, 1.0), -8.0)
    _rotate_bone_world(arm, "J_Bip_L_LowerArm", (1.0, 0.0, 0.0), -18.0)
    _rotate_bone_world(arm, "J_Bip_L_LowerArm", (0.0, 1.0, 0.0), 8.0)

    _rotate_bone_world(arm, "J_Bip_R_Shoulder", (0.0, 1.0, 0.0), -5.0)
    _rotate_bone_world(arm, "J_Aim_R_TopsUpperArm", (0.0, 1.0, 0.0), -54.0)
    _rotate_bone_world(arm, "J_Aim_R_TopsUpperArm", (0.0, 0.0, 1.0), 12.0)
    _rotate_bone_world(arm, "J_Bip_R_UpperArm", (0.0, 1.0, 0.0), -62.0)
    _rotate_bone_world(arm, "J_Bip_R_UpperArm", (0.0, 0.0, 1.0), 14.0)
    # Raise right forearm slightly in a relaxed anime pose so the 5-finger hand is clearly visible!
    _rotate_bone_world(arm, "J_Bip_R_LowerArm", (1.0, 0.0, 0.0), -34.0)
    _rotate_bone_world(arm, "J_Bip_R_Hand", (0.0, 1.0, 0.0), 12.0)

    # Subtle natural finger curl on all 5 fingers (proves real articulated hands!)
    for side, sgn in (("L", 1.0), ("R", -1.0)):
        for finger, c1, c2, c3 in (
            ("Index", 10, 16, 12),
            ("Middle", 16, 22, 16),
            ("Ring", 22, 28, 18),
            ("Little", 28, 32, 20),
        ):
            for seg, ang in ((1, c1), (2, c2), (3, c3)):
                _rotate_bone_world(arm, f"J_Bip_{side}_{finger}{seg}", (0.0, 1.0, 0.0), sgn * ang)
        _rotate_bone_world(arm, f"J_Bip_{side}_Thumb1", (0.0, 1.0, 0.0), sgn * 24.0)
        _rotate_bone_world(arm, f"J_Bip_{side}_Thumb1", (1.0, 0.0, 0.0), -18.0)
        _rotate_bone_world(arm, f"J_Bip_{side}_Thumb2", (0.0, 1.0, 0.0), sgn * 18.0)

    # Natural slight contrapposto leg stance
    _rotate_bone_world(arm, "J_Bip_L_UpperLeg", (0.0, 1.0, 0.0), 3.0)
    _rotate_bone_world(arm, "J_Bip_L_UpperLeg", (1.0, 0.0, 0.0), -3.5)
    _rotate_bone_world(arm, "J_Bip_L_LowerLeg", (1.0, 0.0, 0.0), 5.0)
    _rotate_bone_world(arm, "J_Bip_R_UpperLeg", (0.0, 1.0, 0.0), -4.0)
    _rotate_bone_world(arm, "J_Bip_R_UpperLeg", (1.0, 0.0, 0.0), 2.0)
    _rotate_bone_world(arm, "J_Bip_R_LowerLeg", (1.0, 0.0, 0.0), 3.0)

    # Calm confident anime expression using built-in VRM blend shapes
    if face_obj and face_obj.data.shape_keys:
        kb = face_obj.data.shape_keys.key_blocks
        for name, val in (
            ("Face_Blendshape.Fcl_MTH_Fun", 0.35),
            ("Face_Blendshape.Fcl_MTH_Joy", 0.12),
            ("Face_Blendshape.Fcl_BRW_Fun", 0.25),
            ("Face_Blendshape.Fcl_EYE_Natural", 0.30),
        ):
            if name in kb:
                kb[name].value = val
    bpy.context.view_layer.update()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    vrm_path = ROOT / "assets" / "samples" / "vrm_sample.vrm"
    reset_scene()
    sc = bpy.context.scene
    setup_render(
        sc,
        engine="CYCLES",
        width=520,
        height=680,
        fps=24,
        samples=16,
        motion_blur=False,
        view_transform="Standard",
        look="Medium High Contrast",
        exposure=0.0,
        max_bounces=2,
    )
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0

    # Deep twilight gradient backdrop so bright anime character & cyan rim pop!
    w = sc.world or bpy.data.worlds.new("SampleWorld")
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

    col = get_or_create_collection("SampleStage")
    me_f = bpy.data.meshes.new("StageFloor")
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=6.0)
    bm.to_mesh(me_f)
    bm.free()
    fl = bpy.data.objects.new("StageFloor", me_f)
    fl.data.materials.append(build_npr_cel_mat("FloorMat", "#282342", "#131122", rim_hex=None, rim_strength=0.0, ao_ink_dark=0.0))
    col.objects.link(fl)

    # Import REAL sculpted anime character & apply AMEA 3/4 cel/ink NPR stylization!
    char = load_anime_character(
        vrm_path,
        name="SampleAnimeHero",
        location=(0.0, 0.0, 0.0),
        rotation_z_deg=0.0,
        stylize_npr=True,
        add_outline=True,
        outline_thickness=0.0020,
        outline_hex="#1c0e22",
        rim_hex="#7ce8ff",
        light_dir=(-0.78, -0.40, 0.48),
    )

    arm = char["armature"]
    face_obj = next((m for m in char["meshes"] if "face" in m.name.lower()), None)
    if arm is not None:
        _apply_relaxed_hero_pose(arm, face_obj)

    # Ground exact posed shoes onto Z=0 using evaluated dependency graph vertices
    dg = bpy.context.evaluated_depsgraph_get()
    zs_eval = []
    xs_eval, ys_eval = [], []
    for m in char["meshes"]:
        me_ev = m.evaluated_get(dg).to_mesh()
        for v in me_ev.vertices:
            wc = m.matrix_world @ v.co
            xs_eval.append(wc.x); ys_eval.append(wc.y); zs_eval.append(wc.z)
        m.evaluated_get(dg).to_mesh_clear()
    zmin, zmax = min(zs_eval), max(zs_eval)
    if abs(zmin) > 1e-4:
        arm.location.z -= zmin
        bpy.context.view_layer.update()
        zmax -= zmin
        zmin = 0.0
    h = zmax - zmin
    zmid = (zmin + zmax) * 0.5
    head_pos = arm.matrix_world @ arm.pose.bones["J_Bip_C_Head"].head
    hand_r_pos = arm.matrix_world @ arm.pose.bones["J_Bip_R_Hand"].head

    print("LOADED_CHAR:", json.dumps({
        "height_m": round(h, 3),
        "z_range": [round(zmin, 3), round(zmax, 3)],
        "mesh_names": [m.name for m in char["meshes"]],
        "bone_count": len(char["bone_map"]),
        "head_pos": [round(x, 3) for x in head_pos],
        "hand_r_pos": [round(x, 3) for x in hand_r_pos],
        "shape_key_count": len(face_obj.data.shape_keys.key_blocks) if (face_obj and face_obj.data.shape_keys) else 0,
        "vrm_meta": char["vrm_meta"],
    }, indent=2), flush=True)

    cd = bpy.data.cameras.new("SampleCam")
    cd.sensor_width = 36.0
    cam = bpy.data.objects.new("SampleCam", cd)
    col.objects.link(cam)
    sc.camera = cam

    zhead = head_pos.z + 0.08
    views = [
        ("front", (0.0, -h * 1.88, zmid * 1.03), (0.0, 0.0, zmid * 0.99), 50),
        ("three_q", (-h * 1.18, -h * 1.52, zmid * 1.06), (0.0, 0.0, zmid * 0.99), 50),
        ("back", (0.18, h * 1.88, zmid * 1.05), (0.0, 0.0, zmid * 0.99), 50),
        ("face_ecu", (-0.11, -0.68, zhead + 0.02), (head_pos.x, head_pos.y - 0.02, zhead - 0.015), 68),
        ("hand_ecu", (hand_r_pos.x - 0.14, hand_r_pos.y - 0.44, hand_r_pos.z + 0.02), (hand_r_pos.x - 0.03, hand_r_pos.y - 0.04, hand_r_pos.z - 0.01), 62),
    ]
    cw, ch = 520, 680
    sc.render.resolution_x, sc.render.resolution_y = cw, ch
    sc.render.image_settings.media_type = "IMAGE"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    strip = np.zeros((ch, cw * len(views), 4), dtype=np.float32)

    for idx, (lbl, loc, tgt, lens) in enumerate(views):
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = float(lens)
        fp = OUT_DIR / f"sample_{lbl}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp), check_existing=False)
        try:
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            strip[:, idx * cw:(idx + 1) * cw, :] = px.reshape((ch, cw, 4))
        finally:
            bpy.data.images.remove(im)

    sheet = OUT_DIR / "amea_vrm_character_sample.png"
    out_im = bpy.data.images.new("VRMSampleStrip", width=cw * len(views), height=ch, alpha=True)
    try:
        out_im.pixels.foreach_set(strip.ravel())
        out_im.filepath_raw = str(sheet)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)

    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_DIR / "vrm_sample_styled.blend"))
    print(f"SAVED {sheet}", flush=True)


if __name__ == "__main__":
    main()
