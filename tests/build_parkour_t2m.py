"""Build AMEA's universal Text-to-Motion (MoMask) Parkour Run -> Slide -> Jump `.blend` (NO video!).

Proves Option B end-to-end:
- Real 3D human motion generated locally on RTX 4050 by MoMask (`parkour_combo.bvh`)
- Retargeted cleanly onto our custom anime `.vrm` character (`rig={"ik": False}`)
- Obstacles (overhead slide beam + vault barrier) auto-placed from the ACTUAL evaluated trajectory
- Dynamic tracking camera + cel dust puffs + baked Verlet hair springs
- 4x4 full-combo contact sheet + 2x3 macro close-up proof saved for visual inspection!
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.animation.sakuga_vfx import spawn_dust_puff, spawn_shock_ring, spawn_speed_lines
from engine.char_forge.build_character import build_custom_character
from engine.char_forge.hand_pose import apply_hand_preset
from engine.core import setup_render
from engine.motion.retarget_polish import apply_t2m_bvh_to_character

OUT_DIR = ROOT / "assets" / "samples" / "_out_t2m_parkour"
BVH_PATH = OUT_DIR / "parkour_combo.bvh"
OUT_BLEND = OUT_DIR / "amea_t2m_parkour.blend"


def _em(name: str, color: tuple[float, float, float], strength: float = 1.0) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    nt.nodes.clear()
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*color, 1.0)
    e.inputs[1].default_value = strength
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(e.outputs[0], o.inputs[0])
    return m


def _box(name: str, loc: tuple[float, float, float], size: tuple[float, float, float], mat: bpy.types.Material) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    ob = bpy.context.object
    ob.name = name
    ob.scale = size
    ob.data.materials.append(mat)
    return ob


def _render_grid(sc: bpy.types.Scene, cam: bpy.types.Object, shots, out_path: Path, cols: int, rows: int, cw: int, ch: int) -> None:
    setup_render(sc, engine="CYCLES", width=cw, height=ch, fps=24, samples=8, motion_blur=False, view_transform="Standard", look="Medium High Contrast", exposure=0.0, max_bounces=2)
    sc.cycles.diffuse_bounces = 0
    sc.cycles.glossy_bounces = 1
    sc.cycles.transmission_bounces = 0
    arr = np.zeros((ch * rows, cw * cols, 4), dtype=np.float32)
    for idx, (frame, loc, tgt, lens) in enumerate(shots):
        sc.frame_set(frame)
        bpy.context.view_layer.update()
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = float(lens)
        fp = OUT_DIR / f"_tmp_{idx:02d}.png"
        sc.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(str(fp), check_existing=False)
        try:
            px = np.empty(cw * ch * 4, dtype=np.float32)
            im.pixels.foreach_get(px)
            r, c = (rows - 1) - (idx // cols), idx % cols
            arr[r * ch:(r + 1) * ch, c * cw:(c + 1) * cw, :] = px.reshape((ch, cw, 4))
        finally:
            bpy.data.images.remove(im)
        fp.unlink(missing_ok=True)
    out_im = bpy.data.images.new(out_path.stem, width=cw * cols, height=ch * rows, alpha=True)
    try:
        out_im.pixels.foreach_set(arr.ravel())
        out_im.filepath_raw = str(out_path)
        out_im.file_format = "PNG"
        out_im.save()
    finally:
        bpy.data.images.remove(out_im)


def main() -> None:
    if not BVH_PATH.is_file():
        raise FileNotFoundError(f"Generate BVH first: {BVH_PATH}")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24

    char = build_custom_character({
        "id": "runner_t2m", "name": "runner_t2m",
        "garments": [{"type": "jacket", "color_hex": "#286c96"}],
        "cloth_physics": False,
        "hair": {"style": "none", "remove_base_hair": False},
        "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
        "rig": {"ik": False},
        "face_morph": {
            "jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90,
            "default_expression": {"Face_Blendshape.Fcl_BRW_Angry": 0.55, "Face_Blendshape.Fcl_EYE_Angry": 0.25},
        },
    }, root_dir=ROOT)

    # Shinkai dusk sky + clean rooftop running track extending across full travel vector
    w = bpy.data.worlds.new("T2MSky")
    sc.world = w
    nt = w.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    rm = nt.nodes.new("ShaderNodeValToRGB")
    rm.color_ramp.elements[0].position, rm.color_ramp.elements[0].color = 0.0, (0.48, 0.34, 0.56, 1.0)
    rm.color_ramp.elements[1].position, rm.color_ramp.elements[1].color = 0.52, (0.06, 0.09, 0.22, 1.0)
    nt.links.new(tc.outputs["Generated"], sp.inputs[0])
    nt.links.new(sp.outputs["Z"], rm.inputs[0])
    nt.links.new(rm.outputs[0], nt.nodes["Background"].inputs[0])

    # Apply real MoMask 3D motion BVH onto character with hair springs & clean anatomical hands!
    info = apply_t2m_bvh_to_character(
        BVH_PATH, char, frame_start=1, hand_preset="fist",
        step_twos=0, bake_hair_springs=True, center_xy=True, ground_feet=True,
    )
    f0, f1 = int(info["retarget"]["frame_range"][0]), int(info["retarget"]["frame_range"][1])
    traj = info["trajectory"]
    arm = char["armature"]
    bm = char["bone_map"]

    # Determine actual horizontal travel direction so camera ALWAYS orbits cleanly on the side!
    p0 = Vector(traj["start_hip"])
    p1 = Vector(traj["end_hip"])
    travel = Vector((p1.x - p0.x, p1.y - p0.y, 0.0))
    if travel.length < 0.2:
        travel = Vector((1.0, 0.0, 0.0))
    t_dir = travel.normalized()
    # Camera looks from the character's right/side perpendicular to travel direction!
    cam_side = Vector((t_dir.y, -t_dir.x, 0.0)).normalized()
    mid_xy = (p0 + p1) * 0.5

    # Build rooftop track aligned along travel direction!
    track_len = max(18.0, travel.length + 10.0)
    track_rot_z = math.atan2(t_dir.y, t_dir.x)
    fl = _box("Floor", (mid_xy.x, mid_xy.y, -0.05), (track_len, 8.0, 0.10), _em("M_Floor", (0.11, 0.13, 0.20)))
    fl.rotation_euler.z = track_rot_z
    for off_y, nm in ((-0.82, "StripeA"), (0.82, "StripeB")):
        st = _box(nm, (mid_xy.x + cam_side.x * off_y, mid_xy.y + cam_side.y * off_y, 0.002), (track_len, 0.08, 0.004), _em("M_" + nm, (0.86, 0.88, 0.95), 0.7))
        st.rotation_euler.z = track_rot_z

    # Auto-align SlideBeam & JumpBarrier straight from MoMask's evaluated hip trajectory!
    low_f = int(traj["lowest_hip"]["frame"])
    low_p = Vector(traj["lowest_hip"]["hip"])
    low_head_z = float(traj["lowest_hip"]["head_z"])
    high_f = int(traj["highest_hip"]["frame"])
    high_p = Vector(traj["highest_hip"]["hip"])
    high_min_fz = float(traj["highest_hip"]["min_foot_z"])

    m_haz = _em("M_Hazard", (0.95, 0.58, 0.14), 0.85)
    m_steel = _em("M_Steel", (0.20, 0.23, 0.30), 0.85)

    # Overhead cantilevered slide beam placed just above evaluated head height (post behind runner!)
    beam_bot_z = max(0.95, low_head_z + 0.22)
    beam = _box("SlideBeam", (low_p.x, low_p.y, beam_bot_z + 0.12), (0.30, 1.85, 0.24), m_haz)
    beam.rotation_euler.z = track_rot_z
    post_pos = low_p - cam_side * 0.92
    post = _box("SlidePostBack", (post_pos.x, post_pos.y, (beam_bot_z + 0.24) * 0.5), (0.16, 0.16, beam_bot_z + 0.24), m_steel)
    post.rotation_euler.z = track_rot_z

    # Low jump vault block placed beneath jump apex strictly below lowest evaluated foot!
    bar_h = max(0.28, min(0.68, high_min_fz - 0.12))
    bar = _box("JumpBarrier", (high_p.x, high_p.y, bar_h * 0.5), (0.48, 1.70, bar_h), m_steel)
    bar.rotation_euler.z = track_rot_z
    cap = _box("JumpCap", (high_p.x, high_p.y, bar_h + 0.03), (0.54, 1.76, 0.06), m_haz)
    cap.rotation_euler.z = track_rot_z

    # Layer subtle viewport-safe dust puffs & landing shock ring at evaluated landing foot position!
    billboard_rot_z = math.atan2(-cam_side.x, cam_side.y)
    land_f = min(f1 - 2, high_f + 12)
    sc.frame_set(land_f)
    bpy.context.view_layer.update()
    land_p = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
    d1 = spawn_dust_puff(Vector((low_p.x, low_p.y, 0.06)) + cam_side * 0.22, max(f0 + 1, low_f - 4), duration=10, count=4, direction_x=0.0, radius=0.09, seed=low_f)
    d2 = spawn_dust_puff(Vector((low_p.x, low_p.y, 0.06)) + cam_side * 0.22, low_f, duration=10, count=4, direction_x=0.0, radius=0.10, seed=low_f + 3)
    sr = spawn_shock_ring(Vector((land_p.x, land_p.y, 0.12)) + cam_side * 0.20, land_f, duration=6, start_r=0.08, end_r=0.52)
    for fx_ob in [*d1, *d2, sr]:
        fx_ob.rotation_euler.z = billboard_rot_z

    # Hand transition: open palm during slide -> back to fist for jump & run!
    apply_hand_preset(arm, "L", "open", frame=max(f0 + 2, low_f - 6))
    apply_hand_preset(arm, "R", "open", frame=max(f0 + 2, low_f - 6))
    apply_hand_preset(arm, "L", "fist", frame=min(f1 - 2, low_f + 10))
    apply_hand_preset(arm, "R", "fist", frame=min(f1 - 2, low_f + 10))

    # Tracking camera oriented perpendicular to travel vector!
    cd = bpy.data.cameras.new("T2MCam")
    cd.sensor_width = 36.0
    cd.lens = 42.0
    cam = bpy.data.objects.new("T2MCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    for f in range(f0, f1 + 1, 2):
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        dist = 4.35
        cam_z = max(0.85, hp.z + 0.18)
        cam.location = hp + cam_side * dist + Vector((0.0, 0.0, cam_z - hp.z))
        cam.rotation_euler = (Vector((hp.x, hp.y, max(0.55, hp.z + 0.08))) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

    # --- PROOF 1: 4x4 FULL-COMBO CONTACT SHEET ---
    sheet_frames = np.linspace(f0, f1, 16).astype(int).tolist()
    sheet_shots = []
    for f in sheet_frames:
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        loc = hp + cam_side * 4.45 + Vector((0.0, 0.0, max(0.95, hp.z + 0.18) - hp.z))
        tgt = Vector((hp.x, hp.y, max(0.55, hp.z + 0.08)))
        sheet_shots.append((f, loc, tgt, 42))
    _render_grid(sc, cam, sheet_shots, OUT_DIR / "t2m_parkour_contact_4x4.png", cols=4, rows=4, cw=480, ch=270)

    # --- PROOF 2: 2x3 HIGH-RES MACRO CLOSE-UP (standing, sprint, slide, deepest crouch, apex, stand-stop!) ---
    macro_specs = [
        (f0,        2.4, 0.10, 48),  # 1: Standing straight check (NO barrel chest / backward head!)
        (24,        2.5, 0.10, 46),  # 2: Real sprint arms & legs!
        (low_f - 3, 2.7, 0.16, 44),  # 3: Entering low slide/crouch!
        (low_f,     2.6, 0.18, 44),  # 4: Deepest low pose (head/neck/legs check!)
        (high_f,    2.9, 0.08, 42),  # 5: Jump apex clearing vault block!
        (min(f1 - 2, 130), 2.4, 0.10, 48),  # 6: Settle/stop check (hair & spine!)
    ]
    macro_shots = []
    for f, dist, dz, lens in macro_specs:
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        loc = hp + cam_side * dist + Vector((0.0, 0.0, dz))
        tgt = hp + Vector((0.0, 0.0, 0.10))
        macro_shots.append((f, loc, tgt, lens))
    _render_grid(sc, cam, macro_shots, OUT_DIR / "t2m_parkour_closeup.png", cols=3, rows=2, cw=640, ch=480)

    sc.render.engine = "BLENDER_EEVEE"
    sc.frame_set(f0)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.shading.type = "MATERIAL"
                        sp.region_3d.view_perspective = "CAMERA"
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    (OUT_DIR / "t2m_blender_qa.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print("T2M_INFO:", json.dumps(info, indent=2), flush=True)
    print(f"SAVED {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
