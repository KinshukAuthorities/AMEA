"""Generate the AMEA v4 Anime Parkour Run -> Slide -> Jump Combo (.blend ONLY, no video!) + full Biomech QA.

Produces:
- assets/samples/_out_parkour_v4/amea_parkour_combo.blend  (ready to hit Spacebar in Blender EEVEE Material Preview)
- assets/samples/_out_parkour_v4/parkour_contact_4x4.png   (16 evenly-placed action beats across sprint/slide/jump/land)
- assets/samples/_out_parkour_v4/parkour_closeup_proof.png (2x3 macro check of elbows, collar, armpits, slide brace, fists, knees)
- assets/samples/_out_parkour_v4/biomech_report.json       (per-frame anatomical violations before/after auto-repair)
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

from engine.animation.action_director import (
    AnimeActor,
    action_slide_jump_combo,
    verify_and_fix_scene,
)
from engine.animation.secondary_motion import bake_springs
from engine.char_forge.build_character import build_custom_character
from engine.core import setup_render

OUT_DIR = ROOT / "assets" / "samples" / "_out_parkour_v4"
OUT_BLEND = OUT_DIR / "amea_parkour_combo.blend"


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

    runner = AnimeActor(
        build_custom_character({
            "id": "runner", "name": "runner",
            "garments": [{"type": "jacket", "color_hex": "#286c96"}],
            "cloth_physics": False,
            "hair": {"style": "none", "remove_base_hair": False},
            "weapon": {"type": "none"},
            "outfit": {"hooded_trench_coat": False, "style": "plain"},
            "palette": {"top_hex": "#f2ece2", "pants_hex": "#222430"},
            "face_morph": {
                "jaw_taper": 0.96, "chin_drop": 0.002, "eye_narrow": 0.90,
                "default_expression": {"Face_Blendshape.Fcl_BRW_Angry": 0.65, "Face_Blendshape.Fcl_EYE_Angry": 0.28},
            },
        }, root_dir=ROOT),
        x=-4.2, facing=1,
    )

    # Shinkai-style dusk sky + clean rooftop running track
    w = bpy.data.worlds.new("ParkourSky")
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

    _box("Floor", (0.5, 0.0, -0.05), (22.0, 10.0, 0.10), _em("M_Floor", (0.11, 0.13, 0.20)))
    _box("TrackStripeA", (0.5, -0.78, 0.002), (18.0, 0.08, 0.004), _em("M_Stripe", (0.86, 0.88, 0.95), 0.7))
    _box("TrackStripeB", (0.5, 0.78, 0.002), (18.0, 0.08, 0.004), _em("M_Stripe2", (0.86, 0.88, 0.95), 0.7))

    # Build parkour combo: Sprint -> Slide -> Jump -> Sprint out!
    info = action_slide_jump_combo(
        runner, 1,
        run_dist=2.7,
        slide_dist=2.0,
        jump_dist=2.8,
        peak_height=1.08,
        spawn_vfx=True,
    )
    END = int(info["frame_end"])
    sc.frame_start, sc.frame_end = 1, END
    runner.auto_blink(1, END, period=58)

    # Smooth fluid athletic arcs for locomotion/parkour (BEZIER!)
    runner.apply_timing(step_twos=1)

    # Place real physical parkour obstacles aligned mathematically to slide & jump zones!
    sx0, sx1 = info["slide_range_x"]
    jx0, jx1 = info["jump_range_x"]
    slide_mid_x = 0.5 * (sx0 + sx1)
    jump_mid_x = 0.5 * (jx0 + jx1)

    # Cantilevered gantry beam on the BACK side (y=+0.90) so camera NEVER gets blocked during the slide!
    m_haz = _em("M_Hazard", (0.95, 0.58, 0.14), 0.85)
    m_steel = _em("M_Steel", (0.20, 0.23, 0.30), 0.85)
    _box("SlideBeam", (slide_mid_x, 0.04, 1.24), (0.32, 1.72, 0.24), m_haz)
    _box("SlidePostBack", (slide_mid_x, 0.90, 0.78), (0.16, 0.16, 1.56), m_steel)

    # Low vault barrier centered with clean takeoff clearance (height 0.56m so tucked jump clears with huge daylight!)
    _box("JumpBarrier", (jump_mid_x + 0.18, 0.0, 0.28), (0.48, 1.60, 0.56), m_steel)
    _box("JumpCap", (jump_mid_x + 0.18, 0.0, 0.58), (0.54, 1.66, 0.06), m_haz)

    # Bake velocity-reactive Verlet hair/spring bones AFTER primary motion!
    sp_count = bake_springs(runner.arm, 1, END)

    # Run MANDATORY universal biomechanical audit + auto-repair across EVERY frame!
    kf = info["key_frames"]
    qa = verify_and_fix_scene(
        [runner], 1, END,
        overhead_frames_by_actor={runner.id: info["overhead_frames"]},
        fist_frames_by_actor={runner.id: {kf["sprint"], kf["sprint_out"]}},
        auto_repair=True,
    )
    report = {
        "spring_bones": sp_count,
        "frame_end": END,
        "key_frames": kf,
        "slide_range_x": [round(sx0, 3), round(sx1, 3)],
        "jump_range_x": [round(jx0, 3), round(jx1, 3)],
        "pole_angles_rad": {
            "arm_L": round(runner.arm.pose.bones[runner.bm["lower_arm_L"]].constraints[0].pole_angle, 4),
            "arm_R": round(runner.arm.pose.bones[runner.bm["lower_arm_R"]].constraints[0].pole_angle, 4),
            "leg_L": round(runner.arm.pose.bones[runner.bm["lower_leg_L"]].constraints[0].pole_angle, 4),
            "leg_R": round(runner.arm.pose.bones[runner.bm["lower_leg_R"]].constraints[0].pole_angle, 4),
        },
        "biomech": qa[runner.id],
    }
    print("PARKOUR_QA:", json.dumps(report, indent=2), flush=True)

    # Dynamic tracking camera for live Spacebar playback in Blender!
    cd = bpy.data.cameras.new("ParkourCam")
    cd.sensor_width = 36.0
    cd.lens = 42.0
    cam = bpy.data.objects.new("ParkourCam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    for f in range(1, END + 1, 2):
        sc.frame_set(f)
        hp = runner.world("hips")
        in_slide = kf["slide_enter"] - 2 <= f <= kf["slide_mid"] + 8
        cam_z = 0.68 if in_slide else max(1.02, hp.z + 0.16)
        cam_dist = 3.85 if in_slide else 4.65
        yaw = math.radians(-10.0 * math.sin(f / 26.0))
        cam.location = (hp.x + math.sin(yaw) * cam_dist + 0.25, -math.cos(yaw) * cam_dist, cam_z)
        cam.rotation_euler = (Vector((hp.x + 0.15, 0.0, max(0.55, hp.z + 0.06))) - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 42.0
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)

    # --- PROOF 1: 4x4 FULL-COMBO CONTACT SHEET (NO VIDEO!) ---
    sheet_frames = np.linspace(4, END - 2, 16).astype(int).tolist()
    sheet_shots = []
    for f in sheet_frames:
        sc.frame_set(f)
        hp = runner.world("hips")
        sheet_shots.append((f, (hp.x + 0.15, -4.45, max(0.95, hp.z + 0.18)), (hp.x + 0.15, 0.0, max(0.58, hp.z + 0.08)), 42))
    _render_grid(sc, cam, sheet_shots, OUT_DIR / "parkour_contact_4x4.png", cols=4, rows=4, cw=480, ch=270)

    # --- PROOF 2: 2x3 MACRO CLOSE-UP (elbows, collar/armpits, slide brace, tucked apex, landing, sprint!) ---
    macro_specs = [
        (kf["sprint"],      "chest",  (0.35, -1.45, 0.12), (0.0, 0.0, 0.04), 48),   # 1: Sprint elbows & collar seam!
        (kf["slide_mid"],   "hips",   (0.45, -2.55, 0.32), (0.15, 0.0, 0.18), 44),  # 2: Unobstructed low slide under beam!
        (kf["slide_mid"],   "hand_R", (-0.18, -0.95, 0.26), (0.0, 0.0, 0.04), 50),  # 3: Slide brace wrist/elbow/hand!
        (kf["apex"],        "hips",   (0.35, -2.90, 0.08), (0.08, 0.0, -0.02), 42), # 4: Tucked mid-air jump clearing barrier!
        (kf["landing"],     "hips",   (0.55, -2.15, 0.26), (0.06, 0.0, 0.04), 44),  # 5: Hero superhero landing crouch!
        (kf["sprint_out"],  "chest",  (-0.35, -1.40, 0.12), (0.0, 0.0, 0.04), 48),  # 6: Sprint-out back shoulder & armpit!
    ]
    macro_shots = []
    for f, bone_k, loc_off, tgt_off, lens in macro_specs:
        sc.frame_set(f)
        bp = runner.world(bone_k)
        macro_shots.append((f, bp + Vector(loc_off), bp + Vector(tgt_off), lens))
    _render_grid(sc, cam, macro_shots, OUT_DIR / "parkour_closeup_proof.png", cols=3, rows=2, cw=480, ch=360)

    sc.render.engine = "BLENDER_EEVEE"
    sc.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                for sp in area.spaces:
                    if sp.type == "VIEW_3D":
                        sp.shading.type = "MATERIAL"
                        sp.region_3d.view_perspective = "CAMERA"
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    (OUT_DIR / "biomech_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"SAVED {OUT_BLEND}", flush=True)


if __name__ == "__main__":
    main()
