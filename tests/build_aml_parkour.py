"""Build & Multi-Angle Verify AMEA Motion Language (AML) Sprint -> Slide -> Jump Combo (.blend ONLY!).

Renders BOTH:
- assets/samples/_out_aml_parkour/aml_multiangle_3x3.png  (SIDE, FRONT-3/4, and LOW/HIGH angles of Sprint/Slide/Jump!)
- assets/samples/_out_aml_parkour/aml_contact_4x4.png     (16-frame full-sequence contact sheet)
- assets/samples/_out_aml_parkour/amea_aml_parkour.blend  (ready to play Spacebar in EEVEE Material Preview)
- assets/samples/_out_aml_parkour/aml_qa.json             (strict 3D collision & limb invariance audit)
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
from engine.core import setup_render
from engine.motion_lang import BoxSDF, JIDX, Phase, compile_aml
from engine.motion_lang.blender_bridge import apply_compiled_motion, measure_body_dims

OUT_DIR = ROOT / "assets" / "samples" / "_out_aml_parkour"
OUT_BLEND = OUT_DIR / "amea_aml_parkour.blend"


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
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24

    runner = build_custom_character({
        "id": "aml_runner", "name": "aml_runner",
        "garments": [{"type": "jacket", "color_hex": "#286c96"}],
        "cloth_physics": False,
        "hair": {"style": "none", "remove_base_hair": False},
        "weapon": {"type": "none"},
        "outfit": {"hooded_trench_coat": False, "style": "plain"},
        "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
        "rig": {"ik": False},
        "face_morph": {
            "jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90,
            "default_expression": {"Face_Blendshape.Fcl_BRW_Angry": 0.60, "Face_Blendshape.Fcl_EYE_Angry": 0.25},
        },
    }, root_dir=ROOT)

    # Measure ACTUAL bone lengths straight from the forged .vrm skeleton!
    dims = measure_body_dims(runner)

    # Exact physical obstacle SDFs (compiled directly into collision avoidance!)
    obstacles = [
        BoxSDF("SlideBeam", (-0.1, 0.0, 1.24), (0.30, 1.75, 0.22), "overhead_beam"),
        BoxSDF("JumpBarrier", (2.3, 0.0, 0.27), (0.48, 1.65, 0.54), "vault_box"),
    ]

    # Compact declarative AMEA Motion Language (AML) sequence — ZERO hardcoded limb coordinates!
    phases = [
        Phase("sprint", 1.15, dist_m=3.1, hand_L="fist", hand_R="fist", emotion="determined"),
        Phase("slide",  0.90, dist_m=2.1, side="L", hand_L="relax", hand_R="open", emotion="determined"),
        Phase("jump",   1.10, dist_m=2.7, apex_m=1.02, hand_L="fist", hand_R="fist", emotion="shout"),
        Phase("sprint", 0.95, dist_m=2.5, hand_L="fist", hand_R="fist", emotion="determined"),
    ]
    motion = compile_aml(phases, dims=dims, fps=24.0, start_x=-4.1, obstacles=obstacles, auto_smooth_sigma=0.80)
    res = apply_compiled_motion(runner, motion, frame_start=1, bake_hair=True)
    f0, f1 = res["frame_range"]

    # Environment matching EXACT SDF obstacle boxes (zero mismatch!)
    w = bpy.data.worlds.new("AMLSky")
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

    _box("Floor", (0.8, 0.0, -0.05), (22.0, 9.0, 0.10), _em("M_Floor", (0.11, 0.13, 0.20)))
    _box("StripeA", (0.8, -0.82, 0.002), (20.0, 0.08, 0.004), _em("M_Stripe", (0.86, 0.88, 0.95), 0.7))
    _box("StripeB", (0.8, 0.82, 0.002), (20.0, 0.08, 0.004), _em("M_Stripe2", (0.86, 0.88, 0.95), 0.7))

    m_haz = _em("M_Hazard", (0.95, 0.58, 0.14), 0.85)
    m_steel = _em("M_Steel", (0.20, 0.23, 0.30), 0.85)
    b0, b1 = obstacles[0], obstacles[1]
    _box("SlideBeam", b0.center, b0.size, m_haz)
    # Single rear gantry post (+Y) so side/front-3/4 cameras are unobstructed!
    _box("SlidePostBack", (b0.center[0], 0.92, 0.68), (0.16, 0.16, 1.36), m_steel)
    _box("JumpBarrier", b1.center, b1.size, m_steel)
    _box("JumpCap", (b1.center[0], 0.0, b1.bmax[2] + 0.025), (b1.size[0] + 0.06, b1.size[1] + 0.06, 0.05), m_haz)

    # Viewport-safe VFX tied strictly to phase timing!
    pr = motion.phase_ranges
    f_sl0, f_sl1 = pr[1]["f0"], pr[1]["f1"]
    f_jp0, f_jp1 = pr[2]["f0"], pr[2]["f1"]
    f_sl_mid = (f_sl0 + f_sl1) // 2
    f_jp_apex = (f_jp0 + f_jp1) // 2
    f_jp_land = f_jp1 - 4
    spawn_dust_puff(Vector((pr[1]["x0"] + 0.12, 0.0, 0.06)), f_sl0 + 4, duration=10, count=4, direction_x=-1.0, radius=0.09, seed=11)
    spawn_dust_puff(Vector((0.5 * (pr[1]["x0"] + pr[1]["x1"]) - 0.35, 0.0, 0.06)), f_sl_mid, duration=10, count=4, direction_x=-1.0, radius=0.10, seed=17)
    spawn_speed_lines(Vector((0.5 * (pr[1]["x0"] + pr[1]["x1"]), 0.0, 0.65)), 1.0, f_sl0 + 5, duration=10, count=6, seed=23)
    spawn_shock_ring(Vector((pr[2]["x1"], 0.0, 0.10)), f_jp_land, duration=6, start_r=0.08, end_r=0.56)
    spawn_dust_puff(Vector((pr[2]["x1"], 0.0, 0.06)), f_jp_land, duration=10, count=5, direction_x=1.0, radius=0.11, seed=31)

    report = {
        "phase_ranges": pr,
        "spring_bones": res["spring_bones"],
        "qa": motion.qa,
    }
    print("AML_QA:", json.dumps(report, indent=2), flush=True)

    cd = bpy.data.cameras.new("AMLCam")
    cd.sensor_width = 36.0
    cd.lens = 42.0
    cam = bpy.data.objects.new("AMLCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    arm = runner["armature"]
    bm = runner["bone_map"]

    # Render multi-angle & contact sheets BEFORE adding tracking camera keyframes so frame_set never overrides camera!
    # --- PROOF 1: ZERO-HIDING 3x3 MULTI-ANGLE AUDIT (TRUE SIDE, FRONT-3/4, ALMOST PURE FRONT!) ---
    f_sp = pr[0]["f0"] + 12
    multi_shots = []
    for f_key in (f_sp, f_sl_mid, f_jp_apex):
        sc.frame_set(f_key)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        tgt = hp + Vector((0.08, 0.0, 0.08))
        multi_shots.append((f_key, hp + Vector((0.08, -2.95, 0.18)), tgt, 44))      # SIDE
        multi_shots.append((f_key, hp + Vector((1.95, -2.20, 0.48)), tgt, 44))      # FRONT 3/4
        multi_shots.append((f_key, hp + Vector((2.65, -0.35, 0.36)), tgt, 44))      # ALMOST PURE FRONT!
    _render_grid(sc, cam, multi_shots, OUT_DIR / "aml_multiangle_3x3.png", cols=3, rows=3, cw=540, ch=405)

    # --- PROOF 2: 4x4 FULL-COMBO CONTACT SHEET ---
    sheet_frames = np.linspace(f0, f1, 16).astype(int).tolist()
    sheet_shots = []
    for f in sheet_frames:
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        sheet_shots.append((f, (hp.x + 0.12, -4.45, max(0.92, hp.z + 0.18)), (hp.x + 0.12, 0.0, max(0.55, hp.z + 0.08)), 42))
    _render_grid(sc, cam, sheet_shots, OUT_DIR / "aml_contact_4x4.png", cols=4, rows=4, cw=480, ch=270)

    # NOW key smooth tracking camera for Spacebar playback in Blender!
    for f in range(f0, f1 + 1, 2):
        sc.frame_set(f)
        hp = arm.matrix_world @ arm.pose.bones[bm["hips"]].head
        in_sl = f_sl0 <= f <= f_sl1
        cam.location = (hp.x + 0.15, -3.75 if in_sl else -4.45, 0.72 if in_sl else max(0.98, hp.z + 0.16))
        cam.rotation_euler = (Vector((hp.x + 0.15, 0.0, max(0.50, hp.z + 0.08))) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 42.0
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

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
    (OUT_DIR / "aml_qa.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"SAVED {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
